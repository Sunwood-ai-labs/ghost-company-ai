package main

import (
	"bytes"
	"encoding/base64"
	"encoding/json"
	"image/png"
	"io"
	"mime"
	"net/http"
	"net/url"
	"strings"

	"github.com/mattermost/mattermost/server/public/model"
)

const (
	maxCoverBytes    = 460800
	maxCoverRevision = 1<<53 - 1
)

type coverRecord struct {
	Revision int64  `json:"revision"`
	Preset   string `json:"preset"`
	Image    string `json:"image"`
}

type coverResponse struct {
	ChannelID string `json:"channel_id"`
	CanManage bool   `json:"can_manage"`
	coverRecord
}

func (b backend) coverAccess(uid, id string) (string, bool) {
	c, e := b.api.GetChannel(id)
	if e != nil || c == nil || c.Id != id || c.DeleteAt != 0 || c.IsShared() || !storeIdentity.MatchString(c.TeamId) {
		return "", false
	}
	var permission *model.Permission
	switch c.Type {
	case model.ChannelTypeOpen:
		permission = model.PermissionManagePublicChannelProperties
	case model.ChannelTypePrivate:
		permission = model.PermissionManagePrivateChannelProperties
	default:
		return "", false
	}
	u, e := b.api.GetUser(uid)
	if e != nil || u == nil || u.Id != uid || u.DeleteAt != 0 || u.IsBot {
		return "", false
	}
	t, e := b.api.GetTeam(c.TeamId)
	if e != nil || t == nil || t.Id != c.TeamId || t.DeleteAt != 0 {
		return "", false
	}
	tm, e := b.api.GetTeamMember(c.TeamId, uid)
	if e != nil || tm == nil || tm.TeamId != c.TeamId || tm.UserId != uid || tm.DeleteAt != 0 {
		return "", false
	}
	cm, e := b.api.GetChannelMember(id, uid)
	if e != nil || cm == nil || cm.ChannelId != id || cm.UserId != uid || !b.api.HasPermissionToChannel(uid, id, model.PermissionReadChannel) {
		return "", false
	}
	return c.TeamId, b.api.HasPermissionToChannel(uid, id, permission)
}

func coverPNG(s string) (string, error) {
	if s == "" || len(s) > base64.StdEncoding.EncodedLen(maxCoverBytes) || strings.ContainsAny(s, "\r\n") {
		return "", ErrInvalid
	}
	raw, err := base64.StdEncoding.Strict().DecodeString(s)
	if err != nil || len(raw) > maxCoverBytes {
		return "", ErrInvalid
	}
	cfg, err := png.DecodeConfig(bytes.NewReader(raw))
	if err != nil || cfg.Width < 300 || cfg.Width > 1500 || cfg.Width != 3*cfg.Height {
		return "", ErrInvalid
	}
	reader := bytes.NewReader(raw)
	img, err := png.Decode(reader)
	if err != nil || reader.Len() != 0 {
		return "", ErrInvalid
	}
	var out bytes.Buffer
	if png.Encode(&out, img) != nil || out.Len() > maxCoverBytes {
		return "", ErrInvalid
	}
	return base64.StdEncoding.EncodeToString(out.Bytes()), nil
}

func coverUpdate(r io.Reader) (coverRecord, error) {
	var v coverRecord
	d := json.NewDecoder(r)
	if tok, err := d.Token(); err != nil || tok != json.Delim('{') {
		return v, ErrInvalid
	}
	// Removing each consumed field rejects duplicates and case aliases.
	fields := map[string]any{"expected": &v.Revision, "preset": &v.Preset, "image": &v.Image}
	for len(fields) > 0 {
		tok, err := d.Token()
		key, ok := tok.(string)
		if err != nil || !ok || fields[key] == nil {
			return v, ErrInvalid
		}
		var raw json.RawMessage
		if d.Decode(&raw) != nil || bytes.Equal(raw, []byte("null")) || json.Unmarshal(raw, fields[key]) != nil {
			return v, ErrInvalid
		}
		delete(fields, key)
	}
	if tok, err := d.Token(); err != nil || tok != json.Delim('}') || d.Decode(new(any)) != io.EOF || v.Revision < 0 || v.Revision > maxCoverRevision {
		return v, ErrInvalid
	}
	switch v.Preset {
	case "default", "welcome", "news", "lounge", "sales", "dev", "qa", "ops", "project":
		if v.Image != "" {
			return v, ErrInvalid
		}
	case "custom":
		image, err := coverPNG(v.Image)
		if err != nil {
			return v, err
		}
		v.Image = image
	default:
		return v, ErrInvalid
	}
	return v, nil
}

func coverOrigin(r *http.Request) bool {
	if r.Header.Get("X-Ghost-Cover") != "1" || len(r.Header.Values("X-Ghost-Cover")) != 1 {
		return false
	}
	if site := r.Header.Values("Sec-Fetch-Site"); len(site) != 0 && (len(site) != 1 || !strings.EqualFold(site[0], "same-origin")) {
		return false
	}
	origins := r.Header.Values("Origin")
	if len(origins) == 0 {
		return true
	}
	o, err := url.Parse(origins[0])
	return len(origins) == 1 && err == nil && (o.Scheme == "https" || o.Scheme == "http" && r.TLS == nil) &&
		strings.EqualFold(o.Host, r.Host) && o.User == nil && o.Path == "" && o.RawQuery == "" && o.Fragment == ""
}

func (b backend) covers(w http.ResponseWriter, r *http.Request) {
	uid := r.Header.Get("Mattermost-User-Id")
	if !storeIdentity.MatchString(uid) || len(r.Header.Values("Mattermost-User-Id")) != 1 || len(r.Header.Values("Mattermost-Plugin-ID")) != 0 {
		fail(w, 401)
		return
	}
	id := strings.TrimPrefix(r.URL.Path, "/covers/")
	if !storeIdentity.MatchString(id) || r.URL.RawQuery != "" || r.URL.ForceQuery {
		fail(w, 404)
		return
	}
	if !coverOrigin(r) {
		fail(w, 403)
		return
	}
	switch r.Method {
	case http.MethodGet:
		if r.ContentLength != 0 || len(r.TransferEncoding) != 0 {
			fail(w, 400)
			return
		}
	case http.MethodPost:
		ct, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
		if err != nil || ct != "application/json" || len(r.Header.Values("Content-Type")) != 1 {
			fail(w, 415)
			return
		}
	default:
		fail(w, 405)
		return
	}
	team, manage := b.coverAccess(uid, id)
	if team == "" || r.Method == http.MethodPost && !manage {
		fail(w, 403)
		return
	}
	key := "covers:v1:" + id
	old, err := b.Get(key)
	if err != nil {
		fail(w, 500)
		return
	}
	v := coverRecord{Preset: "default"}
	if old != nil && (json.Unmarshal(old, &v) != nil || v.Revision <= 0 || v.Revision > maxCoverRevision) {
		fail(w, 500)
		return
	}
	if r.Method == http.MethodPost {
		next, err := coverUpdate(http.MaxBytesReader(w, r.Body, 4*maxCoverBytes/3+4096))
		if err != nil {
			fail(w, 400)
			return
		}
		if next.Revision != v.Revision || v.Revision == maxCoverRevision {
			fail(w, 409)
			return
		}
		next.Revision++
		data, err := json.Marshal(next)
		if err != nil {
			fail(w, 500)
			return
		}
		if current, allowed := b.coverAccess(uid, id); current != team || !allowed {
			fail(w, 403)
			return
		}
		if ok, err := b.CAS(key, old, data); err != nil {
			fail(w, 500)
			return
		} else if !ok {
			fail(w, 409)
			return
		}
		v = next
		// Never broadcast the image. Members recheck access on the normal read path.
		b.api.PublishWebSocketEvent("cover_changed", map[string]any{"channel_id": id}, &model.WebsocketBroadcast{ChannelId: id})
	} else if current, allowed := b.coverAccess(uid, id); current != team {
		fail(w, 403)
		return
	} else {
		manage = allowed
	}
	result(w, 200, coverResponse{id, manage, v}, nil)
}

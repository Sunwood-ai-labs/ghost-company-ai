package main

import (
	"encoding/json"
	"io"
	"mime"
	"net/http"
	"sort"
	"strings"

	"github.com/mattermost/mattermost/server/public/model"
)

type departmentChannel struct {
	ID          string `json:"id"`
	Name        string `json:"name"`
	DisplayName string `json:"display_name"`
	Registered  bool   `json:"registered"`
}
type departmentList struct {
	TeamID    string              `json:"team_id"`
	CanManage bool                `json:"can_manage"`
	Channels  []departmentChannel `json:"channels"`
}

// Require exactly two distinct, case-sensitive keys, including an explicit boolean.
func departmentUpdate(r io.Reader) (string, bool, error) {
	d := json.NewDecoder(r)
	if tok, err := d.Token(); err != nil || tok != json.Delim('{') {
		return "", false, ErrInvalid
	}
	var id string
	var registered *bool
	for i := 0; i < 2; i++ {
		key, err := d.Token()
		if err != nil {
			return "", false, ErrInvalid
		}
		switch key {
		case "channel_id":
			if d.Decode(&id) != nil {
				return "", false, ErrInvalid
			}
		case "registered":
			if d.Decode(&registered) != nil {
				return "", false, ErrInvalid
			}
		default:
			return "", false, ErrInvalid
		}
	}
	if tok, err := d.Token(); err != nil || tok != json.Delim('}') || registered == nil || !storeIdentity.MatchString(id) || d.Decode(new(any)) != io.EOF {
		return "", false, ErrInvalid
	}
	return id, *registered, nil
}

func (b backend) departmentAccess(uid, team string) (bool, bool) {
	u, e := b.api.GetUser(uid)
	if e != nil || u == nil || u.Id != uid || u.DeleteAt != 0 || u.IsBot {
		return false, false
	}
	t, e := b.api.GetTeam(team)
	if e != nil || t == nil || t.Id != team || t.DeleteAt != 0 {
		return false, false
	}
	m, e := b.api.GetTeamMember(team, uid)
	if e != nil || m == nil || m.TeamId != team || m.UserId != uid || m.DeleteAt != 0 {
		return false, false
	}
	admin := m.SchemeAdmin || u.IsSystemAdmin()
	for _, role := range strings.Fields(m.Roles) {
		if role == "team_admin" {
			admin = true
		}
	}
	return admin && b.api.HasPermissionToTeam(uid, team, model.PermissionManageTeam), true
}

func (b backend) departments(w http.ResponseWriter, r *http.Request) {
	uid := r.Header.Get("Mattermost-User-Id")
	if !storeIdentity.MatchString(uid) || len(r.Header.Values("Mattermost-User-Id")) != 1 {
		fail(w, 401)
		return
	}
	team := strings.TrimPrefix(r.URL.Path, "/departments/")
	if !storeIdentity.MatchString(team) || r.URL.RawQuery != "" || r.URL.ForceQuery {
		fail(w, 404)
		return
	}
	if r.Header.Get("X-Ghost-Departments") != "1" || len(r.Header.Values("X-Ghost-Departments")) != 1 || strings.EqualFold(r.Header.Get("Sec-Fetch-Site"), "cross-site") || len(r.Header.Values("Sec-Fetch-Site")) > 1 {
		fail(w, 403)
		return
	}
	var target string
	var register bool
	switch r.Method {
	case http.MethodGet:
		if r.ContentLength != 0 || len(r.TransferEncoding) > 0 {
			fail(w, 400)
			return
		}
	case http.MethodPost:
		ct, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
		if err != nil || ct != "application/json" || len(r.Header.Values("Content-Type")) != 1 {
			fail(w, 415)
			return
		}
		target, register, err = departmentUpdate(http.MaxBytesReader(w, r.Body, 4096))
		if err != nil {
			fail(w, 400)
			return
		}
	default:
		fail(w, 405)
		return
	}
	manage, allowed := b.departmentAccess(uid, team)
	if !allowed || target != "" && !manage {
		fail(w, 403)
		return
	}
	key := "departments:v1:" + team
	old, err := b.Get(key)
	if err != nil {
		fail(w, 500)
		return
	}
	// Persist only channel IDs. Invisible departments must survive other admins' edits.
	var ids []string
	if old != nil && (json.Unmarshal(old, &ids) != nil || ids == nil) {
		fail(w, 500)
		return
	}
	registry := make(map[string]bool, len(ids))
	for _, id := range ids {
		if !storeIdentity.MatchString(id) || registry[id] {
			fail(w, 500)
			return
		}
		registry[id] = true
	}
	channels, e := b.api.GetChannelsForTeamForUser(team, uid, false)
	if e != nil {
		fail(w, 500)
		return
	}
	list := departmentList{team, manage, []departmentChannel{}}
	found := false
	for _, c := range channels {
		if c == nil || c.TeamId != team || c.Type != model.ChannelTypePrivate || c.DeleteAt != 0 || !storeIdentity.MatchString(c.Id) || !manage && !registry[c.Id] {
			continue
		}
		m, e := b.api.GetChannelMember(c.Id, uid)
		if e != nil || m == nil || m.ChannelId != c.Id || m.UserId != uid || !b.api.HasPermissionToChannel(uid, c.Id, model.PermissionReadChannel) {
			continue
		}
		if c.Id == target {
			found = true
			registry[target] = register
		}
		list.Channels = append(list.Channels, departmentChannel{c.Id, c.Name, c.DisplayName, registry[c.Id]})
	}
	if target != "" {
		if !found {
			fail(w, 403)
			return
		}
		ids = make([]string, 0, len(registry))
		for id, on := range registry {
			if on {
				ids = append(ids, id)
			}
		}
		sort.Strings(ids)
		next, err := json.Marshal(ids)
		if err != nil {
			fail(w, 500)
			return
		}
		if ok, err := b.CAS(key, old, next); err != nil {
			fail(w, 500)
			return
		} else if !ok {
			fail(w, 409)
			return
		}
	}
	result(w, 200, list, nil)
}

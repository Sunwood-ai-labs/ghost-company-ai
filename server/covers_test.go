package main

import (
	"bytes"
	"encoding/base64"
	"encoding/binary"
	"encoding/json"
	"hash/crc32"
	"image"
	"image/png"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/mattermost/mattermost/server/public/model"
	"github.com/mattermost/mattermost/server/public/plugin"
)

const coverSales = `{"expected":0,"preset":"sales","image":""}`

type coverFake struct {
	*depFake
	permission *model.Permission
	revoke     bool
	writes     int
	events     []string
}

func newCoverFake() *coverFake {
	f := &coverFake{depFake: newDepFake(), permission: model.PermissionManagePrivateChannelProperties}
	f.member.SchemeAdmin = false
	return f
}

func (f *coverFake) GetChannel(id string) (*model.Channel, *model.AppError) {
	for _, c := range f.channels {
		if c.Id == id {
			return c, nil
		}
	}
	return nil, nil
}

func (f *coverFake) HasPermissionToChannel(uid, id string, p *model.Permission) bool {
	if p == model.PermissionReadChannel {
		return f.depFake.HasPermissionToChannel(uid, id, p)
	}
	return uid == depUser && p == f.permission
}

func (f *coverFake) PublishWebSocketEvent(name string, data map[string]any, audience *model.WebsocketBroadcast) {
	if name != "cover_changed" || audience.ChannelId == "" || len(data) != 1 || data["channel_id"] != audience.ChannelId {
		panic("bad cover event scope")
	}
	f.events = append(f.events, audience.ChannelId)
}

func (f *coverFake) KVGet(key string) ([]byte, *model.AppError) {
	if f.revoke {
		f.permission = nil
	}
	return f.depFake.KVGet(key)
}

func (f *coverFake) KVCompareAndSet(key string, old, next []byte) (bool, *model.AppError) {
	f.writes++
	return f.depFake.KVCompareAndSet(key, old, next)
}

func (f *coverFake) request(t *testing.T, id, body string, want int, edit func(*http.Request, *plugin.Context)) coverResponse {
	t.Helper()
	method := "GET"
	if body != "" {
		method = "POST"
	}
	r := httptest.NewRequest(method, "/covers/"+id, strings.NewReader(body))
	r.Header.Set("Mattermost-User-Id", depUser)
	r.Header.Set("X-Ghost-Cover", "1")
	r.Header.Set("Content-Type", "application/json")
	r.Header.Set("Origin", "http://example.com")
	r.Header.Set("Sec-Fetch-Site", "same-origin")
	ctx := &plugin.Context{SessionId: "session"}
	if edit != nil {
		edit(r, ctx)
	}
	w := httptest.NewRecorder()
	o := &office{}
	o.API = f
	o.ServeHTTP(ctx, w, r)
	if w.Code != want || w.Header().Get("Cache-Control") != "no-store" {
		t.Fatalf("got %d, want %d no-store", w.Code, want)
	}
	var v coverResponse
	if want == 200 {
		var m map[string]any
		if json.Unmarshal(w.Body.Bytes(), &m) != nil || len(m) != 5 || json.Unmarshal(w.Body.Bytes(), &v) != nil ||
			m["channel_id"] != id || m["can_manage"] != v.CanManage || m["revision"] != float64(v.Revision) ||
			m["preset"] != v.Preset || m["image"] != v.Image {
			t.Fatal("invalid response")
		}
	}
	return v
}

func TestCoverPersistence(t *testing.T) {
	f := newCoverFake()
	initial := f.request(t, depA, "", 200, nil)
	if !initial.CanManage || initial.Revision != 0 || initial.Preset != "default" || initial.Image != "" {
		t.Fatal(initial)
	}
	saved := f.request(t, depA, coverSales, 200, nil)
	if saved.Revision != 1 || saved.Preset != "sales" || saved != f.request(t, depA, "", 200, nil) {
		t.Fatal(saved)
	}
	f.request(t, depA, coverSales, 409, nil)
	if f.writes != 1 || f.request(t, depB, "", 200, nil).Revision != 0 {
		t.Fatal("stale write or channel collision")
	}
	f.conflict = true
	f.request(t, depB, coverSales, 409, nil)
	if len(f.events) != 1 || f.events[0] != depA {
		t.Fatal("expected one notification to the edited channel")
	}
	if f.writes != 2 || len(f.kv) != 1 {
		t.Fatal("CAS retried or conflict persisted")
	}
}

func TestCoverPermissions(t *testing.T) {
	f := newCoverFake()
	f.channels[0].Type = model.ChannelTypeOpen
	f.member.SchemeAdmin = true
	if f.request(t, depA, "", 200, nil).CanManage {
		t.Fatal("team role bypassed channel permission")
	}
	f.request(t, depA, coverSales, 403, nil)
	f.permission = model.PermissionManagePublicChannelProperties
	f.request(t, depB, coverSales, 403, nil)
	f.request(t, depA, coverSales, 200, nil)
	f = newCoverFake()
	f.revoke = true
	f.request(t, depA, coverSales, 403, nil)
	if f.writes != 0 {
		t.Fatal("wrote after permission revocation")
	}
	shared := true
	for name, change := range map[string]func(*coverFake){
		"bot":         func(f *coverFake) { f.user.IsBot = true },
		"deleted":     func(f *coverFake) { f.user.DeleteAt = 1 },
		"archived":    func(f *coverFake) { f.channels[0].DeleteAt = 1 },
		"shared":      func(f *coverFake) { f.channels[0].Shared = &shared },
		"direct":      func(f *coverFake) { f.channels[0].Type = model.ChannelTypeDirect },
		"group":       func(f *coverFake) { f.channels[0].Type = model.ChannelTypeGroup },
		"other team":  func(f *coverFake) { f.member.TeamId = depB },
		"former":      func(f *coverFake) { f.member.DeleteAt = 1 },
		"nonmember":   func(f *coverFake) { f.missing = true },
		"read denied": func(f *coverFake) { f.unreadable = true },
	} {
		t.Run(name, func(t *testing.T) {
			f := newCoverFake()
			change(f)
			f.request(t, depA, "", 403, nil)
			f.request(t, depA, coverSales, 403, nil)
		})
	}
}

func TestCoverRequestGuards(t *testing.T) {
	f := newCoverFake()
	f.request(t, depA, "", 401, func(_ *http.Request, c *plugin.Context) { c.SessionId = "" })
	f.request(t, depA, "", 401, func(r *http.Request, _ *plugin.Context) { r.Header.Set("Mattermost-Plugin-ID", "other") })
	f.request(t, depA, "", 401, func(r *http.Request, _ *plugin.Context) { r.Header.Add("Mattermost-User-Id", depUser) })
	f.request(t, depA, "", 403, func(r *http.Request, _ *plugin.Context) { r.Header.Del("X-Ghost-Cover") })
	f.request(t, depA, "", 403, func(r *http.Request, _ *plugin.Context) { r.Header.Add("X-Ghost-Cover", "1") })
	f.request(t, depA, "", 403, func(r *http.Request, _ *plugin.Context) { r.Header.Set("Sec-Fetch-Site", "cross-site") })
	f.request(t, depA, coverSales, 403, func(r *http.Request, _ *plugin.Context) { r.Header.Set("Origin", "https://other.example") })
	f.request(t, depA, coverSales, 415, func(r *http.Request, _ *plugin.Context) { r.Header.Set("Content-Type", "text/plain") })
	f.request(t, depA+"?team=x", "", 404, nil)
	for _, invalid := range []string{
		coverSales + "{}",
		`{"expected":0,"preset":"sales"}`,
		`{"expected":0,"preset":"sales","image":"","extra":false}`,
		`{"expected":0,"expected":0,"preset":"sales","image":""}`,
		`{"expected":0,"preset":"sales","image":null}`,
		`{"expected":null,"preset":"sales","image":""}`,
		`{"expected":0,"Preset":"sales","image":""}`,
		`{"expected":0,"preset":"sales","image":"x"}`,
		strings.Replace(coverSales, "sales", "invalid", 1),
		strings.Replace(coverSales, "0", "-1", 1),
		strings.Replace(coverSales, "0", "9007199254740992", 1),
	} {
		f.request(t, depA, invalid, 400, nil)
	}
	if f.writes != 0 {
		t.Fatal("invalid request reached CAS")
	}
}

func TestCoverPNG(t *testing.T) {
	makePNG := func(w, h int) []byte {
		var b bytes.Buffer
		if err := png.Encode(&b, image.NewNRGBA(image.Rect(0, 0, w, h))); err != nil {
			t.Fatal(err)
		}
		return b.Bytes()
	}
	body := func(raw []byte) string {
		return `{"preset":"custom","expected":0,"image":"` + base64.StdEncoding.EncodeToString(raw) + `"}`
	}
	f := newCoverFake()
	raw := makePNG(300, 100)
	for _, bad := range [][]byte{nil, raw[:33], makePNG(297, 99), makePNG(300, 99), makePNG(1503, 501), append(bytes.Clone(raw), 0), make([]byte, maxCoverBytes+1)} {
		f.request(t, depA, body(bad), 400, nil)
	}
	// Insert a valid tEXt chunk between IHDR and IDAT.
	var input bytes.Buffer
	input.Write(raw[:33])
	chunk := []byte("tEXtComment\x00private")
	binary.Write(&input, binary.BigEndian, uint32(len(chunk)-4))
	input.Write(chunk)
	binary.Write(&input, binary.BigEndian, crc32.ChecksumIEEE(chunk))
	input.Write(raw[33:])
	v := f.request(t, depA, body(input.Bytes()), 200, nil)
	clean, err := base64.StdEncoding.DecodeString(v.Image)
	if err != nil || bytes.Contains(clean, chunk) || v != f.request(t, depA, "", 200, nil) {
		t.Fatal("metadata retained or image lost")
	}
	if img, err := png.Decode(bytes.NewReader(clean)); err != nil || img.Bounds() != image.Rect(0, 0, 300, 100) {
		t.Fatal("invalid normalized image")
	}
	f.request(t, depB, body(makePNG(1500, 500)), 200, nil)
}

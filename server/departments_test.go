package main

import (
	"bytes"
	"encoding/json"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/mattermost/mattermost/server/public/model"
	"github.com/mattermost/mattermost/server/public/plugin"
)

const (
	depUser = "uuuuuuuuuuuuuuuuuuuuuuuuuu"
	depTeam = "tttttttttttttttttttttttttt"
	depA    = "aaaaaaaaaaaaaaaaaaaaaaaaaa"
	depB    = "bbbbbbbbbbbbbbbbbbbbbbbbbb"
)

type depFake struct {
	plugin.API
	user                                  model.User
	member                                model.TeamMember
	channels                              []*model.Channel
	manage, conflict, missing, unreadable bool
	kv                                    map[string][]byte
}

func newDepFake() *depFake {
	return &depFake{user: model.User{Id: depUser}, member: model.TeamMember{TeamId: depTeam, UserId: depUser, SchemeAdmin: true}, manage: true, kv: map[string][]byte{}, channels: []*model.Channel{
		{Id: depA, Name: "sales", DisplayName: "Sales", TeamId: depTeam, Type: model.ChannelTypePrivate},
		{Id: depB, Name: "dev", DisplayName: "Development", TeamId: depTeam, Type: model.ChannelTypePrivate},
	}}
}
func (f *depFake) GetUser(string) (*model.User, *model.AppError)    { return &f.user, nil }
func (f *depFake) GetTeam(id string) (*model.Team, *model.AppError) { return &model.Team{Id: id}, nil }
func (f *depFake) GetTeamMember(string, string) (*model.TeamMember, *model.AppError) {
	return &f.member, nil
}
func (f *depFake) GetChannelsForTeamForUser(string, string, bool) ([]*model.Channel, *model.AppError) {
	return f.channels, nil
}
func (f *depFake) GetChannelMember(id, u string) (*model.ChannelMember, *model.AppError) {
	if f.missing {
		return nil, nil
	}
	return &model.ChannelMember{ChannelId: id, UserId: u}, nil
}
func (f *depFake) HasPermissionToTeam(u, id string, p *model.Permission) bool {
	return f.manage && u == depUser && id == f.member.TeamId && p == model.PermissionManageTeam
}
func (f *depFake) HasPermissionToChannel(u, id string, p *model.Permission) bool {
	return !f.unreadable && u == depUser && p == model.PermissionReadChannel
}
func (f *depFake) KVGet(k string) ([]byte, *model.AppError) { return f.kv[k], nil }
func (f *depFake) KVCompareAndSet(k string, old, next []byte) (bool, *model.AppError) {
	if f.conflict || !bytes.Equal(f.kv[k], old) {
		return false, nil
	}
	f.kv[k] = next
	return true, nil
}
func (f *depFake) call(t *testing.T, body string, status int) string {
	t.Helper()
	method := "GET"
	if body != "" {
		method = "POST"
	}
	r := httptest.NewRequest(method, "/departments/"+f.member.TeamId, strings.NewReader(body))
	r.Header.Set("Mattermost-User-Id", depUser)
	r.Header.Set("X-Ghost-Departments", "1")
	r.Header.Set("Content-Type", "application/json")
	w := httptest.NewRecorder()
	o := &office{}
	o.API = f
	o.ServeHTTP(&plugin.Context{SessionId: "session"}, w, r)
	if w.Code != status || w.Header().Get("Cache-Control") != "no-store" {
		t.Fatalf("got %d %s, want %d no-store", w.Code, w.Body, status)
	}
	return w.Body.String()
}
func depBody(id string, v bool) string {
	b, _ := json.Marshal(map[string]any{"channel_id": id, "registered": v})
	return string(b)
}
func TestDepartmentRegistry(t *testing.T) {
	f := newDepFake()
	got := f.call(t, "", 200)
	if !strings.Contains(got, depA) || !strings.Contains(got, depB) || !strings.Contains(got, `"can_manage":true`) {
		t.Fatal(got)
	}
	f.call(t, depBody(depA, true), 200)
	f.call(t, depBody(depB, true), 200)
	f.call(t, depBody(depA, false), 200)
	f.member.SchemeAdmin = false
	got = f.call(t, "", 200)
	if strings.Contains(got, depA) || !strings.Contains(got, depB) || !strings.Contains(got, `"registered":true`) {
		t.Fatal(got)
	}
	f.call(t, depBody(depA, true), 403)
	f.member.TeamId = depA
	if got = f.call(t, "", 200); !strings.Contains(got, `"channels":[]`) {
		t.Fatal(got)
	}
	f.member.TeamId = depTeam
	f.user.Roles = "system_admin"
	f.conflict = true
	f.call(t, depBody(depB, false), 409)
	f.conflict = false
	if got = f.call(t, "", 200); !strings.Contains(got, `"registered":true`) {
		t.Fatal(got)
	}
	for k := range f.kv {
		f.kv[k] = []byte("null")
	}
	f.call(t, depBody(depA, true), 500)
}
func TestDepartmentReject(t *testing.T) {
	for _, change := range []func(*depFake){
		func(f *depFake) { f.user.IsBot = true }, func(f *depFake) { f.user.DeleteAt = 1 },
		func(f *depFake) { f.member.DeleteAt = 1 }, func(f *depFake) { f.manage = false },
		func(f *depFake) { f.channels[0].TeamId = depB }, func(f *depFake) { f.channels[0].DeleteAt = 1 },
		func(f *depFake) { f.channels[0].Type = "G" }, func(f *depFake) { f.channels[0].Type = "D" }, func(f *depFake) { f.channels[0].Type = "O" },
		func(f *depFake) { f.missing = true }, func(f *depFake) { f.unreadable = true },
	} {
		f := newDepFake()
		change(f)
		f.call(t, depBody(depA, true), 403)
		if len(f.kv) != 0 {
			t.Fatal("unauthorized write")
		}
	}
	for _, extra := range []string{"", `,"registered":null`, `,"registered":true,"user_id":"fake"`, `,"registered":true,"registered":false`, `,"registered":true} {`} {
		newDepFake().call(t, `{"channel_id":"`+depA+`"`+extra+"}", 400)
	}
}
func TestDepartmentHTTPBoundaries(t *testing.T) {
	for _, tc := range []struct {
		method, path, header, site, session, pluginID string
		status                                        int
	}{
		{"GET", "", "", "", "s", "", 403},
		{"GET", "", "1", "cross-site", "s", "", 403},
		{"GET", "", "1", "", "", "", 401},
		{"GET", "", "1", "", "s", "other", 401},
		{"DELETE", "", "1", "", "s", "", 405},
		{"GET", "?user_id=other", "1", "", "s", "", 404},
		{"GET", "/extra", "1", "", "s", "", 404},
		{"POST", "", "1", "", "s", "", 415},
	} {
		r := httptest.NewRequest(tc.method, "/departments/"+depTeam+tc.path, nil)
		r.Header.Set("Mattermost-User-Id", depUser)
		r.Header.Set("X-Ghost-Departments", tc.header)
		r.Header.Set("Sec-Fetch-Site", tc.site)
		r.Header.Set("Mattermost-Plugin-ID", tc.pluginID)
		w := httptest.NewRecorder()
		(&office{}).ServeHTTP(&plugin.Context{SessionId: tc.session}, w, r)
		if w.Code != tc.status || w.Header().Get("Cache-Control") != "no-store" {
			t.Fatalf("%+v got %d", tc, w.Code)
		}
	}
}

func TestDepartmentHiddenRegistrationSurvives(t *testing.T) {
	f := newDepFake()
	f.call(t, depBody(depA, true), 200)
	all := f.channels
	f.channels = all[1:]
	if got := f.call(t, depBody(depB, true), 200); strings.Contains(got, depA) {
		t.Fatal(got)
	}
	f.channels = all
	f.member.SchemeAdmin = false
	got := f.call(t, "", 200)
	if !strings.Contains(got, depA) || !strings.Contains(got, depB) {
		t.Fatal(got)
	}
	f.unreadable = true
	if got = f.call(t, "", 200); !strings.Contains(got, `"channels":[]`) {
		t.Fatal(got)
	}
}

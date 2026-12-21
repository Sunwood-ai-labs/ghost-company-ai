// The host supplies the authenticated user after its session and CSRF checks.
// No credentials, local path, user ID or public download link comes from the form.
package main

import (
	"errors"
	"github.com/mattermost/mattermost/server/public/model"
	"github.com/mattermost/mattermost/server/public/plugin"
	"net/http"
	"strings"
)

type office struct{ plugin.MattermostPlugin }
type backend struct{ api plugin.API }

func (b backend) Get(k string) ([]byte, error) {
	value, e := b.api.KVGet(k)
	if e != nil {
		return nil, errors.New("drive read failed")
	}
	return value, nil
}
func (b backend) CAS(k string, old, next []byte) (bool, error) {
	ok, e := b.api.KVCompareAndSet(k, old, next)
	if e != nil {
		return false, errors.New("drive write failed")
	}
	return ok, nil
}

func (b backend) authorized(uid, channel string, write bool) bool {
	c, e := b.api.GetChannel(channel)
	if e != nil || c == nil || c.Id != channel || c.DeleteAt != 0 {
		return false
	}
	switch c.Type {
	case model.ChannelTypePrivate, model.ChannelTypeGroup, model.ChannelTypeDirect:
	default:
		return false
	}
	user, e := b.api.GetUser(uid)
	if e != nil || user == nil || user.Id != uid || user.DeleteAt != 0 {
		return false
	}
	member, e := b.api.GetChannelMember(channel, uid)
	if e != nil || member == nil || member.UserId != uid || member.ChannelId != channel {
		return false
	}
	if !b.api.HasPermissionToChannel(uid, channel, model.PermissionReadChannel) {
		return false
	}
	return !write || (b.api.HasPermissionToChannel(uid, channel, model.PermissionCreatePost) && b.api.HasPermissionToChannel(uid, channel, model.PermissionUploadFile))
}

func (o *office) ServeHTTP(c *plugin.Context, w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	if c == nil || c.SessionId == "" || r.Header.Get("Mattermost-Plugin-ID") != "" {
		fail(w, 401)
		return
	}
	b := backend{o.API}
	if strings.HasPrefix(r.URL.Path, "/covers/") {
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Content-Security-Policy", "default-src 'none'; sandbox")
		b.covers(w, r)
		return
	}
	if strings.HasPrefix(r.URL.Path, "/departments/") {
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Content-Security-Policy", "default-src 'none'; sandbox")
		b.departments(w, r)
		return
	}
	driveHandler{Store{b}, b.authorized}.ServeHTTP(w, r)
}
func main() { plugin.ClientMain(&office{}) }

package main

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestPrivateDriveHTTP(t *testing.T) {
	const member = "aaaaaaaaaaaaaaaaaaaaaaaaaa"
	grant := true
	allow := func(uid, channel string, write bool) bool {
		return grant && channel == testChannel && (uid == testUser || uid == member && !write)
	}
	db := &memoryKV{m: make(map[string][]byte)}
	service := driveHandler{Store{db}, allow}
	base := "/drive/" + testChannel
	request := func(uid, method, path, data string, headers bool) *httptest.ResponseRecorder {
		req := httptest.NewRequest(method, path, strings.NewReader(data))
		req.Header.Set("Mattermost-User-Id", uid)
		if headers {
			req.Header.Set("X-Ghost-Drive", "1")
			req.Header.Set("Content-Type", "application/json")
		}
		w := httptest.NewRecorder()
		service.ServeHTTP(w, req)
		return w
	}
	body := "{\"case\":\"お知らせ\",\"name\":\"案内.txt\",\"expected\":0,\"content\":\"aGVsbG8=\"}"
	for _, item := range []struct {
		user, method, path, body string
		headers                  bool
		status                   int
	}{
		{"", "GET", base, "", true, 401},
		{"bbbbbbbbbbbbbbbbbbbbbbbbbb", "GET", base, "", true, 403},
		{member, "POST", base, body, true, 403},
		{testUser, "POST", base, body, false, 403},
		{testUser, "POST", base, strings.Replace(body, "\"case\"", "\"author\":\"spoof\",\"case\"", 1), true, 400},
		{testUser, "POST", base, body + body, true, 400},
		{testUser, "GET", base + "/../../secret", "", true, 404},
		{testUser, "GET", base + "/" + strings.Repeat("0", 32), "", true, 404},
		{testUser, "DELETE", base, "", true, 405},
	} {
		r := request(item.user, item.method, item.path, item.body, item.headers)
		if r.Code != item.status || strings.Contains(r.Body.String(), "案内") {
			t.Fatalf("request %+v got %d", item, r.Code)
		}
	}
	r := request(testUser, http.MethodPost, base, body, true)
	var ref Revision
	if r.Code != 201 || json.Unmarshal(r.Body.Bytes(), &ref) != nil || ref.Author != testUser || ref.Version != 1 || ref.Channel != testChannel {
		t.Fatal("put", r.Code)
	}
	if request(testUser, "POST", base, body, true).Code != 409 {
		t.Fatal("lost update")
	}
	r = request(member, "GET", base, "", true)
	var index []Revision
	if json.Unmarshal(r.Body.Bytes(), &index) != nil || len(index) != 1 || index[0] != ref || strings.Contains(r.Body.String(), "aGVsbG8=") {
		t.Fatal("bad index")
	}
	r = request(member, "GET", base+"/"+ref.ID, "", true)
	if r.Code != 200 || !bytes.Equal(r.Body.Bytes(), []byte("hello")) || r.Header().Get("Content-Type") != "application/octet-stream" || r.Header().Get("Cache-Control") != "no-store" || r.Header().Get("X-Content-Type-Options") != "nosniff" {
		t.Fatal("read", r.Code)
	}
	grant = false
	for _, path := range []string{base, base + "/" + ref.ID} {
		if request(member, "GET", path, "", true).Code != 403 {
			t.Fatal("revocation")
		}
	}
}

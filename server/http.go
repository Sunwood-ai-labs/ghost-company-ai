package main

import (
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net/http"
	"strings"
)

type driveHandler struct {
	store   Store
	allowed func(uid, channel string, write bool) bool
}

func fail(w http.ResponseWriter, status int) { http.Error(w, http.StatusText(status), status) }

func result(w http.ResponseWriter, status int, body any, err error) {
	if err != nil {
		code := http.StatusInternalServerError
		switch {
		case errors.Is(err, ErrInvalid):
			code = http.StatusBadRequest
		case errors.Is(err, ErrFull):
			code = http.StatusInsufficientStorage
		case errors.Is(err, ErrConflict):
			code = http.StatusConflict
		case errors.Is(err, ErrMissing):
			code = http.StatusNotFound
		}
		fail(w, code)
		return
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(body)
}

func (h driveHandler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.Header().Set("Content-Security-Policy", "default-src 'none'; sandbox")
	user := r.Header.Get("Mattermost-User-Id")
	if !storeIdentity.MatchString(user) {
		fail(w, 401)
		return
	}
	parts := strings.Split(r.URL.Path, "/")
	if (len(parts) != 3 && len(parts) != 4) || parts[0] != "" || parts[1] != "drive" || !storeIdentity.MatchString(parts[2]) || len(parts) == 4 && !storeID.MatchString(parts[3]) || r.URL.RawQuery != "" {
		fail(w, 404)
		return
	}
	if r.Header.Get("X-Ghost-Drive") != "1" || r.Header.Get("Sec-Fetch-Site") == "cross-site" {
		fail(w, 403)
		return
	}
	channel := parts[2]
	write := r.Method == http.MethodPost
	if (!write && r.Method != http.MethodGet) || (write && len(parts) != 3) {
		fail(w, 405)
		return
	}
	if !h.allowed(user, channel, write) {
		fail(w, 403)
		return
	}
	if write {
		ct, _, _ := mime.ParseMediaType(r.Header.Get("Content-Type"))
		if ct != "application/json" {
			fail(w, 415)
			return
		}
		var req struct {
			Case     string `json:"case"`
			Name     string `json:"name"`
			Expected *int   `json:"expected"`
			Content  []byte `json:"content"`
		}
		data := json.NewDecoder(http.MaxBytesReader(w, r.Body, (storeMaxFile+2)/3*4+8192))
		data.DisallowUnknownFields()
		if data.Decode(&req) != nil || req.Expected == nil || data.Decode(&struct{}{}) != io.EOF {
			fail(w, 400)
			return
		}
		// Membership may have changed while a document was in flight.
		if !h.allowed(user, channel, true) {
			fail(w, 403)
			return
		}
		item, err := h.store.Put(channel, req.Case, req.Name, user, *req.Expected, req.Content)
		result(w, 201, item, err)
		return
	}
	if len(parts) == 3 {
		items, err := h.store.List(channel)
		result(w, 200, items, err)
		return
	}
	item, data, err := h.store.Read(channel, parts[3])
	if err != nil {
		result(w, 0, nil, err)
		return
	}
	if !h.allowed(user, channel, false) {
		fail(w, 403)
		return
	}
	w.Header().Set("Content-Type", "application/octet-stream")
	w.Header().Set("Content-Disposition", mime.FormatMediaType("attachment", map[string]string{"filename": item.Name}))
	_, _ = w.Write(data)
}

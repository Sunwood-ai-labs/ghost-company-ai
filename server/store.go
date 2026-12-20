package main

import (
	"bytes"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode"
	"unicode/utf8"
)

type KV interface {
	Get(string) ([]byte, error)
	CAS(string, []byte, []byte) (bool, error)
}
type Store struct{ DB KV }
type Revision struct {
	ID      string `json:"id"`
	Channel string `json:"channel"`
	Case    string `json:"case"`
	Name    string `json:"name"`
	Author  string `json:"author"`
	Digest  string `json:"digest"`
	Version int    `json:"version"`
	Size    int    `json:"size"`
	Created int64  `json:"created"`
}

var (
	ErrInvalid  = errors.New("invalid storage input")
	ErrMissing  = errors.New("revision missing")
	ErrConflict = errors.New("version conflict")
	ErrFull     = errors.New("channel storage full")
	ErrCorrupt  = errors.New("corrupt storage")
)

const (
	storeChunk       = 512 << 10
	storeMaxFile     = 8 << 20
	storeMaxTotal    = 64 << 20
	storeMaxIndex    = 500 << 10
	storeMaxVersions = 300
)

var (
	storeIdentity = regexp.MustCompile("^[a-z0-9]{26}$")
	storeID       = regexp.MustCompile("^[a-f0-9]{32}$")
	storeDigest   = regexp.MustCompile("^[a-f0-9]{64}$")
	// Avoid uploading losers' chunks for simultaneous requests on this server.
	// The KV CAS is still the authority across servers.
	storeLocks [64]sync.Mutex
)

func storeLabel(v string) bool {
	if len(v) == 0 || len(v) > 255 || !utf8.ValidString(v) || strings.TrimSpace(v) != v || strings.HasSuffix(v, ".") {
		return false
	}
	for _, r := range v {
		if !unicode.IsGraphic(r) ||
			unicode.Is(unicode.Other_Default_Ignorable_Code_Point, r) || unicode.Is(unicode.Variation_Selector, r) || unicode.Is(unicode.Join_Control, r) ||
			strings.ContainsRune("/\\:∕⁄⧸／＼﹨∖⧵\u034f\u115f\u1160\u3164\uffa0\u2800", r) ||
			unicode.IsSpace(r) && r != ' ' && r != '　' {
			return false
		}
	}
	return true
}

func storeHash(data []byte) string {
	h := sha256.Sum256(data)
	return hex.EncodeToString(h[:])
}

func storeIndexKey(channel string) string { return "idx:" + channel }

func storePartKey(r Revision, i int) string {
	h := sha256.Sum256([]byte(r.Channel + ":" + r.Digest + ":" + strconv.Itoa(i)))
	return "part:" + base64.RawURLEncoding.EncodeToString(h[:])
}

// The checksum covers the canonical ordered history, including its channel.
// This detects corruption, not a malicious KV operator who can rewrite both.
type storeIndex struct {
	History  []Revision `json:"history"`
	Checksum string     `json:"checksum"`
}

func encodeStoreIndex(history []Revision) ([]byte, error) {
	raw, e := json.Marshal(history)
	if e != nil {
		return nil, e
	}
	return json.Marshal(storeIndex{history, storeHash(raw)})
}

func (s Store) loadStoreIndex(channel string) ([]Revision, []byte, error) {
	if !storeIdentity.MatchString(channel) {
		return nil, nil, ErrInvalid
	}
	raw, e := s.DB.Get(storeIndexKey(channel))
	if e != nil {
		return nil, nil, e
	}
	if raw == nil {
		return []Revision{}, nil, nil
	}
	var idx storeIndex
	if len(raw) > storeMaxIndex || json.Unmarshal(raw, &idx) != nil || len(idx.History) == 0 || len(idx.History) > storeMaxVersions {
		return nil, nil, ErrCorrupt
	}
	seen := map[string]bool{}
	versions := map[[2]string]int{}
	total := 0
	for _, r := range idx.History {
		k := [2]string{r.Case, r.Name}
		versions[k]++
		if r.Channel != channel || !storeID.MatchString(r.ID) || seen[r.ID] ||
			!storeIdentity.MatchString(r.Author) || !storeDigest.MatchString(r.Digest) || !storeLabel(r.Case) || !storeLabel(r.Name) ||
			r.Created <= 0 || r.Size < 1 || r.Size > storeMaxFile || r.Version != versions[k] {
			return nil, nil, ErrCorrupt
		}
		seen[r.ID] = true
		total += r.Size
		if total > storeMaxTotal {
			return nil, nil, ErrCorrupt
		}
	}
	canonical, e := encodeStoreIndex(idx.History)
	if e != nil || !bytes.Equal(raw, canonical) {
		return nil, nil, ErrCorrupt
	}
	return idx.History, raw, nil
}

func (s Store) List(channel string) ([]Revision, error) {
	h, _, e := s.loadStoreIndex(channel)
	if e != nil {
		return nil, e
	}
	for i, j := 0, len(h)-1; i < j; i, j = i+1, j-1 {
		h[i], h[j] = h[j], h[i]
	}
	return h, nil
}

func (s Store) Put(channel, folder, name, author string, expected int, data []byte) (Revision, error) {
	if !storeIdentity.MatchString(channel) || !storeIdentity.MatchString(author) ||
		!storeLabel(folder) || !storeLabel(name) || expected < 0 || len(data) == 0 || len(data) > storeMaxFile {
		return Revision{}, ErrInvalid
	}
	lock := &storeLocks[sha256.Sum256([]byte(channel))[0]%64]
	lock.Lock()
	defer lock.Unlock()
	var id [16]byte
	if _, e := rand.Read(id[:]); e != nil {
		return Revision{}, e
	}
	r := Revision{ID: hex.EncodeToString(id[:]), Channel: channel, Case: folder, Name: name, Author: author, Digest: storeHash(data), Size: len(data)}
	// Retry unrelated remote appends only. Never overwrite a stale version.
	for attempt := 0; attempt < 8; attempt++ {
		h, raw, e := s.loadStoreIndex(channel)
		if e != nil {
			return Revision{}, e
		}
		version, total := 0, 0
		for _, old := range h {
			total += old.Size
			if old.Case == folder && old.Name == name {
				version = old.Version
			}
			if old.ID == r.ID {
				return Revision{}, ErrConflict
			}
		}
		if version != expected {
			return Revision{}, ErrConflict
		}
		if total+r.Size > storeMaxTotal || len(h) >= storeMaxVersions {
			return Revision{}, ErrFull
		}
		r.Version = version + 1
		r.Created = time.Now().UnixMilli()
		next, e := encodeStoreIndex(append(h, r))
		if e != nil {
			return Revision{}, e
		}
		if len(next) > storeMaxIndex {
			return Revision{}, ErrFull
		}
		if attempt == 0 {
			for off := 0; off < len(data); off += storeChunk {
				chunk := data[off:min(off+storeChunk, len(data))]
				key := storePartKey(r, off/storeChunk)
				ok, e := s.DB.CAS(key, nil, chunk)
				if e != nil {
					return Revision{}, e
				}
				if !ok {
					old, e := s.DB.Get(key)
					if e != nil {
						return Revision{}, e
					}
					if !bytes.Equal(old, chunk) {
						return Revision{}, ErrCorrupt
					}
				}
			}
		}
		ok, e := s.DB.CAS(storeIndexKey(channel), raw, next)
		if e != nil {
			return Revision{}, e
		}
		if ok {
			return r, nil
		}
	}
	return Revision{}, ErrConflict
}

func (s Store) Read(channel, id string) (Revision, []byte, error) {
	if !storeID.MatchString(id) {
		return Revision{}, nil, ErrInvalid
	}
	h, _, e := s.loadStoreIndex(channel)
	if e != nil {
		return Revision{}, nil, e
	}
	for _, r := range h {
		if r.ID != id {
			continue
		}
		data := make([]byte, r.Size)
		for off := 0; off < r.Size; off += storeChunk {
			chunk, e := s.DB.Get(storePartKey(r, off/storeChunk))
			if e != nil {
				return Revision{}, nil, e
			}
			if len(chunk) != min(storeChunk, r.Size-off) {
				return Revision{}, nil, ErrCorrupt
			}
			copy(data[off:], chunk)
		}
		if storeHash(data) != r.Digest {
			return Revision{}, nil, ErrCorrupt
		}
		return r, data, nil
	}
	return Revision{}, nil, ErrMissing
}

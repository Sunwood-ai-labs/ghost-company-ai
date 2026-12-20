package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"strings"
	"sync"
	"testing"
	"time"
)

const testChannel = "abcdefghijklmnopqrstuvwxyz"
const testUser = "0123456789abcdefghijklmnop"

type memoryKV struct {
	mu sync.Mutex
	m  map[string][]byte
}

func (db *memoryKV) Get(k string) ([]byte, error) {
	db.mu.Lock()
	defer db.mu.Unlock()
	return bytes.Clone(db.m[k]), nil
}
func (db *memoryKV) CAS(k string, a, b []byte) (bool, error) {
	db.mu.Lock()
	defer db.mu.Unlock()
	if len(k) > 50 || len(b) > 512<<10 {
		panic("KV limit")
	}
	if !bytes.Equal(db.m[k], a) {
		return false, nil
	}
	db.m[k] = bytes.Clone(b)
	return true, nil
}
func testStore() Store { return Store{&memoryKV{m: map[string][]byte{}}} }
func TestHistory(t *testing.T) {
	s := testStore()
	list, e := s.List(testChannel)
	if e != nil || list == nil || len(list) != 0 {
		t.Fatal(list, e)
	}
	put := func(v int, b byte) (Revision, error) {
		return s.Put(testChannel, "案件 A", "資料", testUser, v, []byte{b})
	}
	a, e := put(0, 0)
	if e != nil || a.Version != 1 {
		t.Fatal(a, e)
	}
	b, e := put(1, 1)
	if e != nil || b.Version != 2 || b.ID == a.ID {
		t.Fatal(b, e)
	}
	if _, e = put(1, 2); !errors.Is(e, ErrConflict) {
		t.Fatal(e)
	}
	list, e = s.List(testChannel)
	if e != nil || len(list) != 2 || list[0] != b || list[1] != a {
		t.Fatal(list, e)
	}
	list[1].Name = "changed"
	r, data, e := s.Read(testChannel, a.ID)
	if e != nil || r != a || !bytes.Equal(data, []byte{0}) {
		t.Fatal(r, data, e)
	}
	if _, _, e = s.Read(testUser, a.ID); !errors.Is(e, ErrMissing) {
		t.Fatal(e)
	}
}

func TestInvalidStorageInput(t *testing.T) {
	s := testStore()
	for _, bad := range []string{"", ".", "..", " a", "a ", "a.", "\xff", "a/b", "a\\b", "a／b", "a＼b", "c:file", "a\r", "a\nb", "a\tb", "a\x00b", "a\u202eb", "a\u200bb", "a\u2066b", "a\ufeffb", "a\u00adb", "a\u034fb", "a\ufe0fb", "a\u2028b", strings.Repeat("字", 85) + "a"} {
		for _, pair := range [][2]string{{bad, "ok"}, {"ok", bad}} {
			if _, e := s.Put(testChannel, pair[0], pair[1], testUser, 0, []byte{0}); !errors.Is(e, ErrInvalid) {
				t.Fatalf("%q: %v", pair, e)
			}
		}
	}
	for _, bad := range []string{"", testUser + "1", testUser[:25], strings.ToUpper(testUser), testUser[:25] + "-"} {
		if _, e := s.List(bad); !errors.Is(e, ErrInvalid) {
			t.Fatal(bad, e)
		}
		if _, e := s.Put(testChannel, "folder", "name", bad, 0, []byte{1}); !errors.Is(e, ErrInvalid) {
			t.Fatal(bad, e)
		}
	}
	if _, _, e := s.Read(testChannel, "../bad"); !errors.Is(e, ErrInvalid) {
		t.Fatal(e)
	}
	for _, size := range []int{0, (8 << 20) + 1} {
		if _, e := s.Put(testChannel, "folder", "name", testUser, 0, make([]byte, size)); !errors.Is(e, ErrInvalid) {
			t.Fatal(e)
		}
	}
	if _, e := s.Put(testChannel, "folder", "name", testUser, -1, []byte{1}); !errors.Is(e, ErrInvalid) {
		t.Fatal(e)
	}
	if len(s.DB.(*memoryKV).m) != 0 {
		t.Fatal("unexpected writes")
	}
	if _, e := s.Put(testChannel, strings.Repeat("字", 85), "README", testUser, 0, []byte{0}); e != nil {
		t.Fatal(e)
	}
}

func TestStorageLimits(t *testing.T) {
	s := testStore()
	data := make([]byte, 8<<20)
	for i := 0; i < 16; i++ {
		data[i*(512<<10)] = byte(i)
	}
	digest := sha256.Sum256(data)
	start := time.Now().UnixMilli()
	for i := 0; i < 8; i++ {
		r, e := s.Put(testChannel, "A", "archive.raw", testUser, i, data)
		if e != nil || r.Created < start || r.Created > time.Now().UnixMilli() || r.Digest != hex.EncodeToString(digest[:]) || r.Size != len(data) {
			t.Fatal(r, e)
		}
		if i == 7 {
			_, got, e := s.Read(testChannel, r.ID)
			if e != nil || !bytes.Equal(got, data) {
				t.Fatal(e)
			}
		}
	}
	if _, e := s.Put(testChannel, "B", "archive.raw", testUser, 0, []byte{0}); !errors.Is(e, ErrFull) {
		t.Fatal(e)
	}
	if len(s.DB.(*memoryKV).m) != 17 {
		t.Fatal("unexpected extra chunks")
	}
	if _, e := s.Put(testUser, "A", "archive.raw", testUser, 0, []byte{0}); e != nil {
		t.Fatal(e)
	}
}

func TestHistoryLimits(t *testing.T) {
	for _, name := range []string{"x", strings.Repeat("&", 255)} {
		s := testStore()
		for i := 0; i <= 300; i++ {
			_, e := s.Put(testChannel, name, name, testUser, i, []byte{1})
			if i == 300 || e != nil {
				if !errors.Is(e, ErrFull) || i == 0 || name == "x" && i != 300 || name != "x" && i >= 300 {
					t.Fatal(i, e)
				}
				h, e := s.List(testChannel)
				if e != nil || len(h) != i {
					t.Fatal(i, len(h), e)
				}
				raw, _ := s.DB.Get(storeIndexKey(testChannel))
				if len(raw) > 500<<10 {
					t.Fatal(len(raw))
				}
				t.Logf("accepted %d revisions, %d metadata bytes", i, len(raw))
				break
			}
		}
	}
}

func TestConcurrentStorage(t *testing.T) {
	s := testStore()
	const n = 25
	out := make(chan error, n)
	for i := 0; i < n; i++ {
		go func(i int) { _, e := s.Put(testChannel, "A", "file", testUser, 0, []byte{byte(i)}); out <- e }(i)
	}
	wins := 0
	for i := 0; i < n; i++ {
		e := <-out
		if e == nil {
			wins++
		} else if !errors.Is(e, ErrConflict) {
			t.Fatal(e)
		}
	}
	if wins != 1 || len(s.DB.(*memoryKV).m) != 2 {
		t.Fatal(wins)
	}
	for i := 0; i < n; i++ {
		go func(i int) {
			_, e := s.Put(testChannel, string(rune('a'+i)), "file", testUser, 0, []byte{byte(i)})
			out <- e
		}(i)
	}
	for i := 0; i < n; i++ {
		if e := <-out; e != nil {
			t.Fatal(e)
		}
	}
	h, e := s.List(testChannel)
	if e != nil || len(h) != n+1 {
		t.Fatal(len(h), e)
	}
}

func TestCorruptStorage(t *testing.T) {
	s := testStore()
	m := s.DB.(*memoryKV).m
	data := make([]byte, (512<<10)+1)
	data[len(data)-1] = 8
	r, e := s.Put(testChannel, "A", "README", testUser, 0, data)
	if e != nil {
		t.Fatal(e)
	}
	k := storePartKey(r, 1)
	delete(m, k)
	if _, b, e := s.Read(testChannel, r.ID); !errors.Is(e, ErrCorrupt) || b != nil {
		t.Fatal(e)
	}
	for _, bad := range [][]byte{{7}, {8, 9}} {
		m[k] = bad
		if _, e := s.Put(testChannel, "A", "README", testUser, 1, data); !errors.Is(e, ErrCorrupt) {
			t.Fatal(e)
		}
		if _, b, e := s.Read(testChannel, r.ID); !errors.Is(e, ErrCorrupt) || b != nil {
			t.Fatal(e)
		}
	}
	idx := storeIndexKey(testChannel)
	raw := m[idx]
	m[storeIndexKey(testUser)] = raw
	if _, e := s.List(testUser); !errors.Is(e, ErrCorrupt) {
		t.Fatal(e)
	}
	var parsed storeIndex
	if e = json.Unmarshal(raw, &parsed); e != nil {
		t.Fatal(e)
	}
	parsed.History[0].Name = "other"
	changed, _ := json.Marshal(parsed)
	dup, _ := encodeStoreIndex([]Revision{r, r})
	r.Version = 2
	gap, _ := encodeStoreIndex([]Revision{r})
	for _, bad := range [][]byte{[]byte("{"), changed, dup, gap, make([]byte, (500<<10)+1)} {
		m[idx] = bad
		if _, e := s.List(testChannel); !errors.Is(e, ErrCorrupt) {
			t.Fatal(e)
		}
		if _, e := s.Put(testChannel, "B", "new", testUser, 0, []byte{1}); !errors.Is(e, ErrCorrupt) {
			t.Fatal(e)
		}
	}
}

type competingKV struct {
	*memoryKV
	other      []byte
	rejections int
	fail       bool
}

var errStorageTest = errors.New("storage unavailable")

func (db *competingKV) CAS(k string, old, next []byte) (bool, error) {
	if k == storeIndexKey(testChannel) {
		if db.fail {
			return false, errStorageTest
		}
		if db.other != nil {
			db.m[k] = db.other
			db.other = nil
			return false, nil
		}
		if db.rejections > 0 {
			db.rejections--
			return false, nil
		}
	}
	return db.memoryKV.CAS(k, old, next)
}

func TestRemoteCAS(t *testing.T) {
	for _, folder := range []string{"A", "B"} {
		base := testStore()
		remote, e := base.Put(testChannel, folder, "file", testUser, 0, []byte("remote"))
		if e != nil {
			t.Fatal(e)
		}
		db := &competingKV{memoryKV: base.DB.(*memoryKV)}
		key := storeIndexKey(testChannel)
		db.other = db.m[key]
		delete(db.m, key)
		s := Store{db}
		local, e := s.Put(testChannel, "A", "file", testUser, 0, []byte("local"))
		if folder == "A" && !errors.Is(e, ErrConflict) || folder == "B" && e != nil {
			t.Fatal(folder, e)
		}
		h, e := s.List(testChannel)
		if e != nil || len(h) == 0 || h[len(h)-1] != remote || folder == "A" && len(h) != 1 || folder == "B" && (len(h) != 2 || h[0] != local) {
			t.Fatal(h, e)
		}
		_, b, e := s.Read(testChannel, remote.ID)
		if e != nil || string(b) != "remote" {
			t.Fatal(e)
		}
	}
	db := &competingKV{memoryKV: testStore().DB.(*memoryKV), fail: true}
	s := Store{db}
	put := func() error { _, e := s.Put(testChannel, "A", "file", testUser, 0, []byte("local")); return e }
	if e := put(); !errors.Is(e, errStorageTest) {
		t.Fatal(e)
	}
	if h, e := s.List(testChannel); e != nil || len(h) != 0 {
		t.Fatal(h, e)
	}
	db.fail = false
	db.rejections = 100
	if e := put(); !errors.Is(e, ErrConflict) || db.rejections != 92 {
		t.Fatal(e, db.rejections)
	}
	db.rejections = 0
	if e := put(); e != nil || len(db.m) != 2 {
		t.Fatal(e)
	}
}

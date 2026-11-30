package services

import (
	"compress/gzip"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"sync"
	"testing"
	"time"

	"lectio/agent/internal/api"
	"lectio/agent/internal/models"
)

type sentBatch struct {
	sensors []string
	waiting int
}

func recordingServer(t *testing.T) (*[]sentBatch, *sync.Mutex, *api.Client) {
	var got []sentBatch
	var mu sync.Mutex
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body io.Reader = r.Body
		if r.Header.Get("Content-Encoding") == "gzip" {
			zr, err := gzip.NewReader(r.Body)
			if err != nil {
				w.WriteHeader(http.StatusBadRequest)
				return
			}
			body = zr
		}
		var b models.Batch
		_ = json.NewDecoder(body).Decode(&b)
		sb := sentBatch{waiting: -1}
		if b.Waiting != nil {
			sb.waiting = *b.Waiting
		}
		for _, rd := range b.Readings {
			sb.sensors = append(sb.sensors, rd.Snapshot.SensorID)
		}
		mu.Lock()
		got = append(got, sb)
		mu.Unlock()
		w.WriteHeader(http.StatusAccepted)
		_ = json.NewEncoder(w).Encode(models.BatchResponse{Status: "accepted", Received: len(b.Readings), Stored: len(b.Readings)})
	}))
	t.Cleanup(s.Close)
	c := api.New(s.URL, "test", 3*time.Second)
	c.SetDeviceKey("device-key-1234567890")
	return &got, &mu, c
}

func TestBacklogSendsTheNewestReadingFirst(t *testing.T) {
	got, mu, c := recordingServer(t)
	u, buf := uploader(t, c)
	u.BacklogBatch = 10
	add := func(name string) {
		_ = buf.Put(models.Batch{Readings: []models.Reading{{EventID: NewEventID(), Snapshot: models.Snapshot{SensorID: name}}}})
		time.Sleep(2 * time.Millisecond) // file names order by time
	}
	for i := 0; i < 30; i++ {
		add(fmt.Sprintf("old%02d", i))
	}
	// A new reading arrives before every request, as when each upload takes
	// as long as the reading interval (a slow server). Catching up must still
	// move forward, with the newest reading in front every time.
	for round := 0; round < 4; round++ {
		live := fmt.Sprintf("new%d", round)
		add(live)
		if _, err := u.sendOnce(context.Background()); err != nil {
			t.Fatal(err)
		}
		mu.Lock()
		last := (*got)[len(*got)-1]
		mu.Unlock()
		if last.sensors[0] != live {
			t.Fatalf("round %d: the newest reading should be first: %+v", round, last)
		}
		if round == 0 && (len(last.sensors) != 10 || last.sensors[1] != "old00" || last.waiting != 21) {
			t.Fatalf("the newest, then the oldest waiting, 10 in all: %+v", last)
		}
	}
	if n := buf.Stats().Batches; n != 0 {
		t.Fatalf("backlog not cleared: %d left", n)
	}
	mu.Lock()
	defer mu.Unlock()
	if (*got)[3].waiting != 0 {
		t.Fatalf("the last request says nothing is waiting: %+v", (*got)[3])
	}
}

func TestNoBacklogSendsEachReadingWithNothingWaiting(t *testing.T) {
	got, mu, c := recordingServer(t)
	u, buf := uploader(t, c)
	put(buf, 1)
	if _, err := u.sendOnce(context.Background()); err != nil {
		t.Fatal(err)
	}
	mu.Lock()
	defer mu.Unlock()
	if len(*got) != 1 || len((*got)[0].sensors) != 1 || (*got)[0].waiting != 0 {
		t.Fatalf("got %+v", *got)
	}
}

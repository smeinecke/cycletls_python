package main

import (
	"sync"
	"testing"
)

// TestGetOrCreateClientConcurrentCacheHits exercises concurrent hits for the
// same pooled client. LastUsed is mutable metadata, so cache hits must not
// update it while holding only the shard read lock.
func TestGetOrCreateClientConcurrentCacheHits(t *testing.T) {
	browser := Browser{UserAgent: "cycletls-client-pool-race-test"}
	const workers = 8
	const callsPerWorker = 50

	var wg sync.WaitGroup
	errs := make(chan error, workers*callsPerWorker)
	for i := 0; i < workers; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := 0; j < callsPerWorker; j++ {
				_, err := getOrCreateClient(browser, 5, false, browser.UserAgent, true, "")
				if err != nil {
					errs <- err
				}
			}
		}()
	}
	wg.Wait()
	close(errs)

	for err := range errs {
		if err != nil {
			t.Fatalf("getOrCreateClient failed: %v", err)
		}
	}
}

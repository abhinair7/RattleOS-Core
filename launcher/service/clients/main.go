// Many questions at once to the service, in Go with its standard library alone: TOKEN=... go run ./clients < questions.txt
// Eight are on their way at the same time. The answers come in the order of the questions, and Ctrl+C stops all of them.
package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/signal"
	"sync"
	"time"
)

type answer struct {
	Text string `json:"text"`
	err  error
}

func ask(ctx context.Context, c *http.Client, address, token, question string) (a answer) {
	body, _ := json.Marshal(map[string]string{"text": question})
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, address+"/ask", bytes.NewReader(body))
	if err != nil {
		return answer{err: err}
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+token)
	res, err := c.Do(req)
	if err != nil {
		return answer{err: err}
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK {
		return answer{err: fmt.Errorf("the service answered %s", res.Status)}
	}
	a.err = json.NewDecoder(io.LimitReader(res.Body, 1<<20)).Decode(&a)
	return a
}

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()
	address := os.Getenv("ADDRESS")
	if address == "" {
		address = "http://127.0.0.1:8000"
	}
	var questions []string
	for in := bufio.NewScanner(os.Stdin); in.Scan(); {
		if in.Text() != "" {
			questions = append(questions, in.Text())
		}
	}
	client, answers := &http.Client{Timeout: 60 * time.Second}, make([]answer, len(questions))
	var wait sync.WaitGroup
	free := make(chan struct{}, 8)
	for i, q := range questions {
		wait.Add(1)
		free <- struct{}{}
		go func(i int, q string) {
			defer func() { <-free; wait.Done() }()
			answers[i] = ask(ctx, client, address, os.Getenv("TOKEN"), q)
		}(i, q)
	}
	wait.Wait()
	bad := 0
	for i, a := range answers {
		if a.err != nil {
			bad++
			fmt.Fprintf(os.Stderr, "%s: %v\n", questions[i], a.err)
			continue
		}
		fmt.Printf("%s\n    %s\n", questions[i], a.Text)
	}
	if bad > 0 {
		os.Exit(1)
	}
}

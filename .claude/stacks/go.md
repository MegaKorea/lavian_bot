# Stack: go (Go service — e.g. Gin/Echo/net/http + GORM/sqlc + PostgreSQL)

## Toolchain
| Step | Command (inside the tier) |
|------|------|
| install | `go mod download` |
| format | `gofmt -w . && go mod tidy` |
| lint | `go vet ./... && golangci-lint run ./...` |
| test | `go test ./... -race -count=1` |
| run (dev) | `go run ./cmd/<app>` (or `air`) |
| migrate | `goose -dir migrations up` (if used) |
| build | `go build ./...` |

## Architecture conventions
- Clean-ish layering: `cmd/` → `internal/handler` (transport) → `internal/service` → `internal/repository`; `internal/config`.
- `context.Context` first arg everywhere; respect cancellation; timeouts on all outbound calls.
- Errors wrapped with `%w`, sentinel/typed errors for domain cases; no panics in request paths.
- Interfaces defined where they are consumed; constructors take dependencies explicitly.

## Testing
- Table-driven tests; `httptest` for handlers; fakes over mocks; testcontainers only for integration tests.
- Subtest names cite ACs: `t.Run("AC-2 start shows menu", …)`.

## Implement checklist
- [ ] Migrations are reversible and added for schema changes
- [ ] Config via env, validated at startup; `.env.example` updated
- [ ] `go vet`, lint, `go test -race` green

## Review checklist
- [ ] Scope matches the TASK
- [ ] No goroutine leaks (every goroutine has an exit path), no data races
- [ ] Errors not swallowed; no secrets logged
- [ ] SQL parameterized; transactions where multi-step writes need atomicity

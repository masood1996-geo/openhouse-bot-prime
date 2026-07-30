# ADR 0002: Bounded recovery and scoped circuit breakers

Status: Accepted

## Context

The legacy runner logged repeated failure warnings but continued issuing requests.
The smart-crawler path had a separate failure counter that did not protect the main
Hunter path.

## Decision

Use one reusable circuit-breaker implementation in the main Hunter path, scoped by
source URL, domain, crawler type, and configured managed provider. Recovery recipes
may execute only registered safe handlers and must independently verify the next
operation before reporting success.

Circuit state is process-local for in-memory tests and persisted beside a file-backed
listing database in normal runtime. Recovery attempts use the same persistence
boundary to avoid unbounded restart loops.

The older smart-crawler counter remains isolated to its standalone asynchronous
batch helper. It is not described as system-wide protection.

The base crawler's older process-local dead-URL cache remains as a narrow transport
optimization. A cached cooldown now raises a typed failure instead of returning an
empty-success result, so the top-level breaker remains authoritative and observable.

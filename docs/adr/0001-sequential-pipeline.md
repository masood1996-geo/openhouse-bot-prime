# ADR 0001: Keep the sequential pipeline terminology

Status: Accepted

## Context

OpenHouse executes configuration, crawl routing, filtering, processing,
deduplication, and notification in sequence. `EventBus` provides typed process-local
telemetry, bounded in-memory history, counters, and subscribers.

The repository has no durable workflow-instance table, permitted-transition model,
idempotent transition command, or event replay mechanism.

## Decision

Describe the runtime as a sequential workflow with typed structured events. Do not
call it a durable state machine or event-sourced system.

## Future state-machine boundary

A future implementation must introduce a workflow ID, explicit states and guarded
transitions, durable transition evidence, idempotency keys, retry/escalation and
terminal states, restart/resume behavior, migrations, and invalid-transition tests.
Listing deduplication cannot serve as workflow persistence.

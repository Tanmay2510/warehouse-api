# DESIGN.md — Warehouse Management API

> The brief asks for the primary `DESIGN.md` at the UI repository root. This file is the API-side
> source and will be copied or linked there.

## Interpretation
TODO: How the brief maps to features, and what is in and out of scope.

## Architecture and data model
TODO: Django apps, the request flow (view → serializer → service), the models and their relationships.

## Workflows
TODO: Load, unload, user administration, demo seeding, and what each one does to the data.

## Permissions matrix
TODO: A table of endpoints against roles (admin, auditor, technician).

## Auth
TODO: JWT access and refresh tokens, lifetimes, how a deactivated user loses access.

## Validation and failure handling
TODO: Field rules, workflow constraints, the error JSON shape and the error codes.

## Concurrency
TODO: Row locking, unique constraints, stale-state detection on unload, SQLite vs Postgres behaviour.

## History chart definition
TODO: How daily occupied and free values are defined, how sample history is generated, and how it
matches the current state.

## Assumptions
TODO

## Trade-offs
TODO

## Deferred work
TODO

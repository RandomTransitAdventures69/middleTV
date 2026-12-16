# MIDDLETV APPLICATION MANAGER — PLATFORM INFRASTRUCTURE ENGINEERING ASSIGNMENT

Act as a senior operating-system platform engineering team.

The application manager is critical infrastructure. Every application depends on its correctness.

Your assignment is to audit and engineer the entire application lifecycle system.

## 1. Application discovery

Audit:

- Application registration
- Application discovery
- Application metadata
- Application identifiers
- Missing application handling
- Invalid application manifests
- Duplicate registrations
- Application availability

Ensure discovery is deterministic and does not depend on filesystem ordering.

## 2. Application lifecycle

Verify:

- Application launch
- Application shutdown
- Application switching
- Focus management
- Resource cleanup
- Error recovery
- Failed application startup
- Unexpected application termination
- Repeated launch attempts

Prevent orphaned processes and leaked resources.

## 3. Integration contracts

Establish consistent interfaces between applications and shared services.

Avoid tightly coupling individual applications to unrelated implementation details.

Validate application metadata and API contracts.

## 4. Reliability

The application manager must not crash the entire middleTV environment because one application fails.

Implement appropriate isolation, error reporting, cleanup, and recovery mechanisms consistent with the existing architecture.

## 5. Performance

Avoid unnecessary background processes, repeated discovery, excessive memory consumption, and expensive application initialization.

## 6. Security

Validate application paths and metadata.

Do not execute arbitrary files discovered in application directories.

Ensure application loading follows explicit trust and validation rules.

## 7. Testing

Test discovery, registration, launch, shutdown, switching, invalid manifests, missing applications, failed initialization, and unexpected termination.

Include integration tests using multiple real application implementations.

## Definition of done

The application manager must reliably manage every supported application without allowing one application's failure to destabilize the entire environment.

Implement the necessary improvements and produce a detailed architecture and test report.
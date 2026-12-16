# MIDDLETV — CROSS-APPLICATION SYSTEM INTEGRATION AND ACCEPTANCE REVIEW

Act as an independent senior engineering review organization.

You are responsible for verifying that the entire middleTV ecosystem works as one cohesive product.

Do not limit this review to individual application functionality.

## 1. Application integration

Verify interactions between:

- Spotify
- Jellyfin
- Files
- Settings
- Clock
- Flight Tracker
- About
- Profiles
- Wallpaper system
- Application manager

Discover any additional applications in the repository and include them.

## 2. Shared infrastructure

Audit:

- Configuration management
- Profile management
- Application lifecycle
- Logging
- Error handling
- Shared APIs
- Data persistence
- Resource management
- Network handling

Identify inconsistent implementations and duplicated functionality.

## 3. Real-world workflows

Test complete user workflows rather than isolated functions.

Examples:

- Start middleTV and select a profile.
- Change a setting and verify that it persists.
- Open Spotify and authenticate.
- Open Jellyfin and browse a library.
- Open Files and browse network storage.
- Change wallpapers and switch profiles.
- Navigate between applications using supported input devices.
- Recover from an application failure.
- Restart middleTV and verify persistent state.

Use actual integrations wherever possible.

## 4. Hardware and operating environment

Verify behavior against the project's actual supported hardware and operating systems.

Pay particular attention to:

- Raspberry Pi hardware compatibility, where applicable
- Memory consumption
- Startup time
- Display resolution
- Input devices
- Remote-control navigation
- Network interruptions
- Application switching

Do not claim hardware compatibility without testing it.

## 5. Regression prevention

Run the complete test suite.

Add regression tests for defects discovered during this review.

Ensure that fixing one application does not break another.

## 6. Final acceptance criteria

Produce an application-by-application acceptance report.

For every application, include:

- Functional status
- Integration status
- Test coverage
- Known defects
- Performance findings
- Security findings
- Outstanding work

Classify findings by severity.

Do not conceal failed tests or downgrade defects simply to achieve a passing report.

## FINAL OBJECTIVE

middleTV must operate as a cohesive, dependable software platform.

A collection of applications that individually launch successfully is not sufficient.

The entire product must work together, reliably, under realistic operating conditions.
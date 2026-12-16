# MIDDLETV PROFILES — PRODUCTION IDENTITY AND PREFERENCES ENGINEERING ASSIGNMENT

Act as a senior account, identity, and personalization engineering team.

Your assignment is to make middleTV Profiles reliable, predictable, and properly integrated with every supported application.

## 1. Profile lifecycle

Audit and verify:

- Profile creation
- Profile selection
- Profile editing
- Profile deletion
- Default profile
- Profile persistence
- Startup profile selection
- Missing profile handling
- Duplicate profile prevention

## 2. Preference isolation

Ensure each profile maintains the appropriate independent preferences.

Audit:

- Wallpapers
- Application preferences
- Media preferences
- UI preferences
- Settings
- Accessibility preferences
- Other existing profile-specific configuration

One profile must not accidentally overwrite another profile's preferences.

## 3. Application integration

Every application must correctly identify the active profile and respect its supported preferences.

Verify Spotify, Jellyfin, Files, Clock, and other applications.

Pay particular attention to account-specific integrations and configuration boundaries.

Do not assume that changing a middleTV profile automatically changes an external Spotify or Jellyfin account.

## 4. Data integrity and security

- Validate profile identifiers.
- Prevent path traversal.
- Prevent accidental profile data deletion.
- Handle missing or corrupted profile data.
- Preserve data during migrations.
- Ensure profile switching does not leak private preferences.
- Handle incomplete profile creation safely.

## 5. Startup experience

Audit the profile selection experience.

Ensure startup behavior is predictable and supports the existing middleTV startup architecture.

## 6. Testing

Test profile creation, switching, deletion, persistence, isolation, missing configuration, and application integration.

Test multiple profiles with different settings.

## Definition of done

Profiles must provide reliable preference isolation and consistent application integration.

Implement all necessary fixes and document the verified behavior.
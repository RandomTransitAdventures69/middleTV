# MIDDLETV SPOTIFY — PRODUCTION ENGINEERING ASSIGNMENT

Act as a senior music-platform engineering team responsible for the Spotify application within middleTV.

Your objective is to bring this application to an exceptionally high standard of reliability, usability, security, and maintainability.

This is a full engineering assignment, not a cosmetic UI redesign.

## 1. Authentication and account management

- Audit the complete Spotify OAuth implementation.
- Ensure authentication, callback handling, token refresh, and expiration work correctly.
- Handle revoked permissions and disconnected accounts.
- Ensure credentials and tokens are stored securely.
- Prevent accidental credential exposure in logs, configuration, and error messages.
- Provide clear recovery paths when authentication fails.

## 2. Music discovery

Audit and improve:

- Track search
- Artist search
- Album search
- Playlist browsing
- Track metadata
- Search result accuracy
- Empty and failed search states
- Pagination where applicable

Ensure search results are useful, correctly attributed, and responsive.

## 3. Playback and media controls

Verify every supported playback operation:

- Play and pause
- Skip and previous
- Seeking
- Volume
- Shuffle
- Repeat
- Queue management
- Playback state synchronization
- Device selection, where supported

Never report successful playback when Spotify has rejected or failed the operation.

Respect Spotify API restrictions and actual account capabilities.

## 4. Interface engineering

Create a cohesive television-friendly music experience.

- Design for remote controls and keyboard navigation.
- Ensure focus states are always visible.
- Prevent inaccessible controls.
- Keep important playback information easy to find.
- Handle long titles, missing artwork, and unavailable content.
- Ensure responsive layouts.
- Maintain consistency with the middleTV design system.

## 5. Reliability and testing

Test authentication, playback, API failures, expired tokens, missing devices, unavailable tracks, and network interruptions.

Add meaningful automated tests.

Mock external Spotify services only in tests, never as a substitute for production functionality.

## 6. Definition of done

Every implemented feature must have a verified implementation and appropriate tests.

Provide a detailed report of:
- Defects discovered
- Changes made
- Authentication test results
- Playback test results
- UI and accessibility findings
- Remaining API limitations

Do not stop after auditing. Implement and verify the necessary fixes.
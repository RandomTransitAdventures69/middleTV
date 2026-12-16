# MIDDLETV JELLYFIN — PRODUCTION ENGINEERING ASSIGNMENT

Act as a senior media-platform engineering team responsible for middleTV's Jellyfin integration.

Your assignment is to make Jellyfin a dependable, fully functional television media experience.

## 1. Server connectivity

Audit:

- Server discovery and configuration
- Manual server connections
- URL validation
- Connection failures
- Authentication
- Session management
- Network interruptions
- Multiple configured servers, if supported

Ensure users receive useful error messages rather than unexplained failures.

## 2. Library browsing

Verify:

- Movies
- Television series
- Seasons
- Episodes
- Music, where supported
- Collections
- Metadata
- Posters and backdrops
- Search
- Sorting and filtering
- Continue watching
- Recently added content

Ensure navigation and metadata remain consistent.

## 3. Playback

Audit the complete playback pipeline.

- Media selection
- Playback initialization
- Direct play and supported transcoding workflows
- Subtitle selection
- Audio track selection
- Seeking
- Pause and resume
- Playback progress
- Playback failure recovery
- Session cleanup

Verify actual playback behavior on the supported target hardware.

Do not claim compatibility with codecs or formats that have not been tested.

## 4. Television UX

- Design around remote-first navigation.
- Provide clear focus states.
- Avoid accidental playback interruptions.
- Support readable metadata.
- Handle missing artwork.
- Provide appropriate loading and error states.
- Ensure playback controls are predictable.

## 5. Security

- Protect authentication tokens.
- Validate server URLs.
- Avoid exposing credentials in logs.
- Handle untrusted server responses safely.
- Avoid insecure assumptions about local networks.

## 6. Testing and completion

Test against a real Jellyfin server wherever possible.

Add automated tests for API integration, authentication, library browsing, playback state, and error handling.

Document unsupported functionality and hardware limitations.

Deliver a complete defect report and implement the necessary fixes. Do not substitute a mock media player for the real Jellyfin integration.
# MIDDLETV WALLPAPER SYSTEM — PRODUCTION ENGINEERING ASSIGNMENT

Act as a senior graphics and desktop-environment engineering team.

Your assignment is to make middleTV wallpaper functionality reliable, performant, and visually consistent.

## 1. Wallpaper management

Audit:

- Default wallpapers
- User-provided wallpapers
- Wallpaper selection
- Wallpaper persistence
- Missing wallpaper handling
- Unsupported image formats
- Image loading
- Wallpaper changes
- Profile-specific wallpapers

## 2. Image processing

Verify:

- Resolution handling
- Aspect ratios
- Scaling
- Cropping
- Large image handling
- Transparency
- Unsupported formats
- Corrupted images

Avoid unnecessarily decoding huge images at full resolution when displaying them on smaller screens.

## 3. Screensavers

If screensavers or slideshows exist, verify:

- Activation behavior
- Timing
- Transitions
- Image selection
- Recovery to the previous interface
- Resource usage
- Interaction with playback and other applications

Do not interrupt active media playback unexpectedly.

## 4. Performance

Prevent excessive memory consumption and unnecessary image processing.

Ensure wallpaper transitions do not cause noticeable UI freezes.

## 5. Testing

Test missing files, corrupt images, oversized images, unsupported formats, profile switching, persistence, and display resolution changes.

## Definition of done

Wallpaper and screensaver functionality must work reliably across supported hardware and display configurations.

Implement necessary fixes and provide a performance and reliability report.
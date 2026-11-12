# middleTV — Bug Reports & Development Backlog

**Project:** middleTV  
**Type:** Bug fixes, UI consistency, and feature requests  
**Status:** Open

---

## 1. Critical — Application & System Stability

### BUG-001: Flight Tracker crashes the operating system
- **Issue:** Launching or using the Flight Tracker can crash the entire operating system.
- **Expected:** Flight Tracker should operate without affecting system stability.
- **Priority:** Critical

### BUG-002: Adding a server crashes the application
- **Issue:** Attempting to add a server causes the application to crash.
- **Expected:** Server configuration should complete successfully, with invalid configurations handled gracefully.
- **Priority:** Critical

### BUG-003: YouTube application crashes Python
- **Issue:** Launching or using the YouTube application causes the Python runtime to crash.
- **Additional issue:** The application opens in an inconsistent, incorrectly sized window.
- **Expected:** YouTube should run within the standard application lifecycle and use the OS window dimensions.
- **Priority:** Critical

---

## 2. High — UI & Theme Consistency

### BUG-004: Clock font does not follow the active theme
- **Issue:** The clock does not correctly synchronize its typography with the selected system theme.
- **Expected:** Clock typography should inherit the active theme's font configuration.

### BUG-005: Terminal does not match the active theme
- **Issue:** The terminal interface does not follow the visual styling of the rest of the operating system.
- **Expected:** Terminal should inherit the active theme's colors, typography, and UI styling.

### BUG-006: Wallpaper settings do not work
- **Issue:** Changing the wallpaper through Settings does not work correctly.
- **Expected:** Users should be able to select, preview, apply, and persist wallpapers.

### BUG-007: Dialog boxes lack remote-friendly navigation
- **Issue:** Dialog boxes do not provide an obvious Back or Cancel action when navigating with a remote.
- **Expected:** All dialogs should provide clear navigation and dismissal controls.

### BUG-008: UI scaling does not work
- **Issue:** The UI scaler does not correctly resize the interface.
- **Expected:** UI scaling should consistently affect supported application interfaces and system components.

### BUG-009: Applications do not follow the active theme
- **Issue:** Spotify and YouTube do not consistently follow the operating system's selected theme.
- **Expected:** All applications should use the centralized system theme configuration.

---

## 3. High — Navigation & Input

### BUG-010: No controller support
- **Issue:** The operating system lacks game controller navigation support.
- **Expected:** Support for:
  - Xbox One controllers
  - PlayStation DualSense controllers
  - Standard keyboard navigation as a fallback
- **Requirements:** D-pad navigation, focus indicators, selection, Back, and consistent input handling.

### BUG-011: No profile switcher
- **Issue:** Users cannot switch between configured system profiles.
- **Expected:** Provide a profile switcher accessible through the main interface or Settings.

---

## 4. Medium — System Features

### BUG-012: No screensaver
- **Issue:** The operating system does not provide screensaver functionality.
- **Expected:** Implement a configurable screensaver with idle-time activation and user-controlled dismissal.

### BUG-013: No notification system
- **Issue:** Applications and system services cannot display standardized notifications.
- **Expected:** Provide a centralized notification system with consistent styling and remote navigation.

---

## 5. Medium — Files & Network Integration

### BUG-014: Files application lacks SMB support
- **Issue:** The Files application cannot access SMB network shares.
- **Expected:** Implement SMB support, including:
  - Adding network shares
  - Connecting to existing shares
  - Browsing directories
  - Opening supported files
  - Handling authentication
  - Saving configured shares

### BUG-015: USB device discovery should be restricted to USB
- **Issue:** Device discovery behavior needs to be restricted to USB-connected devices.
- **Expected:** Device discovery should only enumerate supported USB devices unless another discovery mechanism is explicitly requested by the user.

---

## 6. Architectural Improvement — Centralized UI Configuration

### FEATURE-001: Centralized system theme and UI configuration

**Problem:**
Individual applications currently implement inconsistent UI styling and configuration behavior.

**Proposed solution:**
Create a centralized system-wide UI configuration service.

All applications should consume the same configuration rather than independently defining their appearance.

**Configuration should include:**
- Active theme
- Background and foreground colors
- Accent colors
- Typography and font sizes
- UI scaling
- Window dimensions and layout conventions
- Corner radii and component styling
- Focus and selection indicators

**Requirements:**
1. Applications must inherit the current system theme automatically.
2. Changing the theme should update supported applications consistently.
3. UI scaling should be managed centrally.
4. Application developers should not need to independently implement basic system styling.
5. Settings should be the primary interface for modifying system-wide UI configuration.
6. Configuration should persist across reboots.
7. Applications should gracefully handle unavailable or unsupported theme properties.

**Acceptance criteria:**
- Clock, Terminal, Spotify, YouTube, and system dialogs follow the same active theme.
- Changing themes does not require restarting the entire OS.
- UI scaling behaves consistently across supported applications.
- Settings exposes the relevant system-wide configuration.

---

## 7. General Development Requirements

- Applications must not crash the operating system when they fail.
- Applications should follow a consistent lifecycle and window management model.
- Remote-first navigation must be supported throughout the OS.
- Keyboard navigation must remain available.
- Application interfaces must follow the centralized theme configuration.
- Error messages should be understandable and provide recovery options.
- Settings changes should persist across restarts.

---

## Suggested Implementation Order

1. Resolve OS-level stability issues.
2. Fix application runtime and lifecycle problems.
3. Implement centralized theme configuration.
4. Repair remote navigation and controller support.
5. Fix Settings, wallpaper, and UI scaling.
6. Implement SMB support in Files.
7. Implement notifications and screensaver.
8. Implement profile switching.
9. Perform cross-application consistency testing.

**End of backlog.**

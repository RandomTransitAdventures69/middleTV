# MIDDLETV FLIGHT TRACKER — PRODUCTION ENGINEERING ASSIGNMENT

Act as a senior aviation-data and geospatial software engineering team.

Your assignment is to make middleTV Flight Tracker a reliable, accurate, and usable aviation information application.

## 1. Flight data

Audit all existing flight data integrations.

Verify:

- Flight search
- Flight identification
- Aircraft information
- Flight status
- Origin and destination
- Departure and arrival information
- Available tracking information
- Data timestamps
- API availability
- Rate limits

Never fabricate flight positions, statuses, aircraft details, or timestamps.

Clearly distinguish unavailable data from actual flight information.

## 2. Data integrity

- Validate API responses.
- Handle incomplete records.
- Handle stale information.
- Identify missing fields.
- Prevent duplicate records.
- Handle malformed responses.
- Respect provider rate limits.
- Display data freshness.

## 3. Maps and visualization

If the application supports mapping, verify:

- Geographic coordinates
- Map rendering
- Flight positions
- Route visualization
- Zoom and navigation
- Missing location handling
- Geographic projection accuracy

Do not present estimated routes as actual observed aircraft positions.

## 4. Interface

Provide a television-friendly aviation information interface.

- Clear flight identification
- Readable flight status
- Useful aircraft information
- Appropriate loading states
- Clear unavailable-data messages
- Remote-friendly navigation
- Consistent visual hierarchy

## 5. Reliability and testing

Test API failures, rate limits, stale records, missing aircraft data, invalid coordinates, and interrupted network connections.

Use realistic fixtures for automated tests.

Verify live provider integrations separately where possible.

## Definition of done

Flight information must be correctly attributed, timestamped, and presented without misleading users.

Implement necessary fixes and provide a full engineering report.
# MIDDLETV ABOUT — SYSTEM INFORMATION ENGINEERING ASSIGNMENT

Act as a senior platform engineering and technical documentation team.

Your responsibility is to make the middleTV About application an accurate, trustworthy representation of the running system.

## 1. System identification

Audit the information displayed by About.

Where supported, correctly report:

- middleTV version
- Build identifier
- Release channel
- Operating system
- Kernel version
- Hardware model
- Processor
- Memory
- Storage
- Network information
- Runtime environment

All reported values must come from actual system information sources.

Do not hardcode hardware specifications or version numbers.

## 2. Version management

Verify:

- Version consistency
- Build metadata
- Release identification
- Development builds
- Missing version metadata
- Unknown build information

Ensure the displayed version matches the actual running build.

## 3. Open-source compliance

Audit license and attribution information.

Ensure third-party licenses are represented accurately.

Do not claim licensing compliance without verifying the applicable dependencies and their licenses.

## 4. Diagnostics

If system diagnostics are implemented, ensure they report accurate information without exposing secrets, tokens, private configuration, or unnecessary personal data.

## 5. Interface

Provide a polished and readable About experience.

Keep technical information organized and understandable.

Ensure remote navigation works correctly.

## 6. Testing

Test version reporting, missing metadata, hardware detection, malformed system information, and license display.

## Definition of done

About must never display fabricated or stale system information.

Implement the required fixes and produce a detailed verification report.
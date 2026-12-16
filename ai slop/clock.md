# MIDDLETV CLOCK — PRODUCTION ENGINEERING ASSIGNMENT

Act as a senior timekeeping and scheduling software engineering team.

Your assignment is to make middleTV Clock accurate, reliable, and dependable.

## 1. Timekeeping

Verify:

- System time retrieval
- Local time
- Time zone handling
- Daylight saving transitions
- 12-hour and 24-hour formats
- Date formatting
- Midnight transitions
- Time synchronization behavior

Use authoritative system time rather than maintaining an unreliable independent clock.

## 2. Alarms

Audit and implement every existing alarm feature.

- Alarm creation
- Editing
- Deletion
- Enable and disable
- Recurring alarms
- One-time alarms
- Persistent storage
- Alarm triggering
- Dismissal
- Snoozing, if supported
- Multiple simultaneous alarms

Ensure alarms survive application restarts and system reboots where the platform supports it.

## 3. Reliability

Handle:

- Time zone changes
- System sleep and resume
- Application restarts
- Missed alarm events
- Invalid alarm configurations
- Duplicate alarm scheduling
- Configuration corruption

Avoid relying exclusively on a UI refresh loop for alarm execution.

## 4. Interface

Create a clean, television-friendly clock interface.

- Large readable time display
- Consistent 24-hour format support
- Clear date display
- Accessible alarm controls
- Remote-friendly navigation
- Predictable interaction
- Clear active alarm indicators

## 5. Testing

Test time transitions, recurring schedules, restart persistence, daylight saving behavior, invalid configurations, and alarm triggering.

Use controlled clocks and deterministic tests wherever possible.

## Definition of done

The displayed time must be accurate, alarm behavior must be verified, and persistence must work reliably.

Do not claim alarm reliability without testing the underlying scheduling mechanism.
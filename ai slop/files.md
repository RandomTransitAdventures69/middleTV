# MIDDLETV FILES — PRODUCTION ENGINEERING ASSIGNMENT

Act as a senior filesystem and storage engineering team.

Your responsibility is to make the middleTV Files application safe, reliable, predictable, and fully functional.

## 1. Filesystem operations

Audit and verify:

- Directory browsing
- File browsing
- File metadata
- File opening
- Directory navigation
- File copying
- Moving
- Renaming
- Deletion
- Sorting
- Hidden files
- Large directories
- File type handling

Every operation must handle errors and permission restrictions correctly.

## 2. Network storage

Audit supported network storage integrations, including SMB and any existing NFS support.

Verify:

- Server connections
- Authentication
- Share browsing
- Connection recovery
- Network interruption handling
- Read and write permissions
- Invalid server configurations
- Disconnected network drives

Support existing middleTV storage workflows, including transitdocs where configured.

## 3. Data safety

This application handles user data. Treat data integrity as a critical requirement.

- Prevent accidental overwrites.
- Confirm destructive operations.
- Handle interrupted file transfers.
- Detect permission failures.
- Prevent path traversal.
- Validate filesystem paths.
- Avoid following unsafe symbolic links.
- Do not silently ignore failed operations.
- Do not delete or modify unrelated files.

## 4. Performance

Ensure directory browsing remains responsive with large collections.

Avoid loading entire directory trees unnecessarily.

Handle large files without excessive memory consumption.

## 5. Interface

Build a television-friendly file browser with:

- Remote navigation
- Keyboard navigation
- Clear file and directory identification
- Readable metadata
- Useful sorting
- Predictable selection behavior
- Clear operation feedback

## 6. Testing

Create tests for filesystem operations, permissions, network failures, invalid paths, large directories, interrupted transfers, and destructive-operation safeguards.

Use temporary test directories and isolated test storage.

## Definition of done

All supported operations must be verified. No destructive operation may silently fail or report success incorrectly.

Deliver a complete engineering report and implement the required fixes.
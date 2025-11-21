# Add Favorite to Index

This command helps you add a new favorite HTML file to the index.html favorites section.

## How to Add a New Favorite

1. **Locate the file** you want to add as a favorite:
   ```bash
   find . -name "filename.html"
   ```

2. **Edit the `generate_index.py` file** and find the FAVORITES section at the top:
   ```python
   # ==================== FAVORITES SECTION ====================
   # Edit this list to add/remove favorite files
   # Format: ("Display Name", "relative/path/to/file.html")
   FAVORITES = [
       ("ATO 1.0", "miliconvert/format-docs/trunk/bl13/1_Messages/ATO 1.0.html"),
       ("ACO 1.0", "miliconvert/format-docs/trunk/bl13/1_Messages/ACO 1.0.html"),
   ]
   # ===========================================================
   ```

3. **Add your new favorite** to the list:
   ```python
   FAVORITES = [
       ("ATO 1.0", "miliconvert/format-docs/trunk/bl13/1_Messages/ATO 1.0.html"),
       ("ACO 1.0", "miliconvert/format-docs/trunk/bl13/1_Messages/ACO 1.0.html"),
       ("SITREP 1.0", "miliconvert/format-docs/trunk/bl13/1_Messages/SITREP 1.0.html"),  # NEW!
   ]
   ```

4. **Regenerate the index.html**:
   ```bash
   python3 generate_index.py
   ```

## Format

Each favorite entry is a tuple with two parts:
- **Display Name**: The text shown on the favorite card (can be anything)
- **File Path**: The relative path from the root to the HTML file

Example:
```python
("My Favorite Doc", "path/to/document.html")
```

## Tips

- Keep display names short and descriptive
- Use the exact relative path (no leading `./`)
- The script will show an error icon if the file doesn't exist
- Favorites appear in a grid at the top of the index page
- You can remove favorites by deleting the line from the FAVORITES list

## File Location

- Script: `generate_index.py`
- Output: `index.html`
- This command: `.claude/commands/favorite.md`

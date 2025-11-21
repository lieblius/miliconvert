#!/usr/bin/env python3
import os
from pathlib import Path

# ==================== FAVORITES SECTION ====================
# Edit this list to add/remove favorite files
# Format: ("Display Name", "relative/path/to/file.html")
FAVORITES = [
    ("ATO 1.0", "miliconvert/format-docs/trunk/bl13/1_Messages/ATO 1.0.html"),
    ("ACO 1.0", "miliconvert/format-docs/trunk/bl13/1_Messages/ACO 1.0.html"),
]
# ===========================================================


def collect_html_files():
    """Collect all HTML files organized by directory structure"""
    html_files = []

    for root, dirs, files in os.walk("."):
        for file in files:
            if file.endswith(".html") or file.endswith(".htm"):
                filepath = os.path.join(root, file)
                # Remove leading ./
                filepath = filepath[2:] if filepath.startswith("./") else filepath
                html_files.append(filepath)

    return sorted(html_files)


def build_tree(files):
    """Build a nested dictionary tree structure from file paths"""
    tree = {}

    for filepath in files:
        parts = filepath.split(os.sep)
        current = tree

        for i, part in enumerate(parts):
            if i == len(parts) - 1:  # It's a file
                if "_files_" not in current:
                    current["_files_"] = []
                current["_files_"].append((part, filepath))
            else:  # It's a directory
                if part not in current:
                    current[part] = {}
                current = current[part]

    return tree


def generate_favorites_html():
    """Generate the favorites section HTML"""
    html = """
        <div class="favorites">
            <h2>⭐ Favorites</h2>
            <div class="favorites-grid">
"""

    for name, path in FAVORITES:
        # Check if file exists
        if os.path.exists(path):
            html += f'                <a href="{path}" class="favorite-card" target="_blank">\n'
            html += '                    <div class="favorite-icon">📄</div>\n'
            html += f'                    <div class="favorite-name">{name}</div>\n'
            html += "                </a>\n"
        else:
            html += f'                <div class="favorite-card disabled" title="File not found: {path}">\n'
            html += '                    <div class="favorite-icon">❌</div>\n'
            html += f'                    <div class="favorite-name">{name}</div>\n'
            html += "                </div>\n"

    html += """            </div>
        </div>
"""
    return html


def generate_html(tree, files):
    """Generate the complete HTML index"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>MiliConvert Documentation - Complete Index</title>
    <style>
        * {{
            box-sizing: border-box;
        }}
        
        body {{
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            max-width: 1400px;
            margin: 0 auto;
            padding: 20px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
        }}
        
        .container {{
            background-color: white;
            border-radius: 10px;
            padding: 30px;
            box-shadow: 0 10px 40px rgba(0,0,0,0.2);
        }}
        
        h1 {{
            color: #333;
            border-bottom: 4px solid #667eea;
            padding-bottom: 15px;
            margin-bottom: 20px;
            font-size: 2.5em;
        }}
        
        h2 {{
            color: #667eea;
            margin-top: 30px;
            margin-bottom: 15px;
            font-size: 1.8em;
        }}
        
        .stats {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 20px;
            border-radius: 8px;
            margin-bottom: 30px;
            display: flex;
            justify-content: space-around;
            flex-wrap: wrap;
        }}
        
        .stat-item {{
            text-align: center;
            padding: 10px;
        }}
        
        .stat-number {{
            font-size: 2em;
            font-weight: bold;
        }}
        
        .stat-label {{
            font-size: 0.9em;
            opacity: 0.9;
        }}
        
        .favorites {{
            background: linear-gradient(135deg, #ffeaa7 0%, #fdcb6e 100%);
            padding: 25px;
            border-radius: 8px;
            margin-bottom: 30px;
            box-shadow: 0 4px 15px rgba(0,0,0,0.1);
        }}
        
        .favorites h2 {{
            margin-top: 0;
            color: #2d3436;
        }}
        
        .favorites-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
            gap: 15px;
            margin-top: 15px;
        }}
        
        .favorite-card {{
            background: white;
            padding: 20px;
            border-radius: 8px;
            text-align: center;
            text-decoration: none;
            color: #2d3436;
            transition: all 0.3s;
            box-shadow: 0 2px 8px rgba(0,0,0,0.1);
            border: 2px solid transparent;
        }}
        
        .favorite-card:hover {{
            transform: translateY(-5px);
            box-shadow: 0 5px 20px rgba(0,0,0,0.2);
            border-color: #667eea;
        }}
        
        .favorite-card.disabled {{
            opacity: 0.5;
            cursor: not-allowed;
        }}
        
        .favorite-icon {{
            font-size: 2.5em;
            margin-bottom: 10px;
        }}
        
        .favorite-name {{
            font-weight: bold;
            font-size: 1.1em;
        }}
        
        .controls {{
            margin-bottom: 20px;
            display: flex;
            gap: 10px;
            flex-wrap: wrap;
        }}
        
        .btn {{
            padding: 10px 20px;
            background-color: #667eea;
            color: white;
            border: none;
            border-radius: 5px;
            cursor: pointer;
            font-size: 14px;
            transition: background-color 0.3s;
        }}
        
        .btn:hover {{
            background-color: #764ba2;
        }}
        
        .search-box {{
            flex: 1;
            min-width: 300px;
            padding: 10px;
            border: 2px solid #667eea;
            border-radius: 5px;
            font-size: 14px;
        }}
        
        .tree {{
            font-family: 'Courier New', monospace;
            font-size: 14px;
            line-height: 1.6;
        }}
        
        .tree-item {{
            margin-left: 0;
        }}
        
        .tree-folder {{
            margin-left: 20px;
        }}
        
        .folder-toggle {{
            cursor: pointer;
            user-select: none;
            padding: 5px;
            border-radius: 3px;
            transition: background-color 0.2s;
        }}
        
        .folder-toggle:hover {{
            background-color: #f0f0f0;
        }}
        
        .folder-toggle::before {{
            content: '📁 ';
            margin-right: 5px;
        }}
        
        .folder-toggle.open::before {{
            content: '📂 ';
        }}
        
        .folder-name {{
            font-weight: bold;
            color: #667eea;
        }}
        
        .file-link {{
            display: block;
            padding: 3px 5px;
            margin: 2px 0;
            color: #0066cc;
            text-decoration: none;
            border-radius: 3px;
            transition: background-color 0.2s;
        }}
        
        .file-link:hover {{
            background-color: #e8f4f8;
            text-decoration: underline;
        }}
        
        .file-link::before {{
            content: '📄 ';
            margin-right: 5px;
        }}
        
        .folder-content {{
            display: none;
            margin-left: 20px;
            border-left: 2px solid #e0e0e0;
            padding-left: 10px;
        }}
        
        .folder-content.open {{
            display: block;
        }}
        
        .hidden {{
            display: none !important;
        }}
        
        .no-results {{
            text-align: center;
            padding: 40px;
            color: #999;
            font-size: 1.2em;
        }}
    </style>
</head>
<body>
    <div class="container">
        <h1>🗂️ MiliConvert Documentation Index</h1>
        
        <div class="stats">
            <div class="stat-item">
                <div class="stat-number">{len(files)}</div>
                <div class="stat-label">Total HTML Files</div>
            </div>
            <div class="stat-item">
                <div class="stat-number">{len([d for d in Path(".").rglob("*") if d.is_dir()])}</div>
                <div class="stat-label">Directories</div>
            </div>
            <div class="stat-item">
                <div class="stat-number">{len(FAVORITES)}</div>
                <div class="stat-label">Favorites</div>
            </div>
        </div>
"""

    html += generate_favorites_html()

    html += """        
        <div class="controls">
            <button class="btn" onclick="expandAll()">Expand All</button>
            <button class="btn" onclick="collapseAll()">Collapse All</button>
            <input type="text" class="search-box" id="searchBox" placeholder="Search files... (type to filter)" oninput="searchFiles()">
        </div>
        
        <h2>📚 All Documentation</h2>
        <div class="tree" id="treeContainer">
"""

    html += render_tree(tree, "")

    html += """
        </div>
        <div class="no-results hidden" id="noResults">No files found matching your search.</div>
    </div>
    
    <script>
        function toggleFolder(element) {
            const content = element.nextElementSibling;
            const toggle = element.querySelector('.folder-toggle');
            
            if (content.classList.contains('open')) {
                content.classList.remove('open');
                toggle.classList.remove('open');
            } else {
                content.classList.add('open');
                toggle.classList.add('open');
            }
        }
        
        function expandAll() {
            document.querySelectorAll('.folder-content').forEach(el => {
                el.classList.add('open');
            });
            document.querySelectorAll('.folder-toggle').forEach(el => {
                el.classList.add('open');
            });
        }
        
        function collapseAll() {
            document.querySelectorAll('.folder-content').forEach(el => {
                el.classList.remove('open');
            });
            document.querySelectorAll('.folder-toggle').forEach(el => {
                el.classList.remove('open');
            });
        }
        
        function searchFiles() {
            const searchTerm = document.getElementById('searchBox').value.toLowerCase();
            const allFiles = document.querySelectorAll('.file-link');
            const allFolders = document.querySelectorAll('.tree-item');
            let visibleCount = 0;
            
            if (searchTerm === '') {
                // Reset view
                allFiles.forEach(file => {
                    file.classList.remove('hidden');
                });
                allFolders.forEach(folder => {
                    folder.classList.remove('hidden');
                });
                collapseAll();
                document.getElementById('noResults').classList.add('hidden');
                return;
            }
            
            // Hide all first
            allFiles.forEach(file => {
                file.classList.add('hidden');
            });
            
            // Show matching files
            allFiles.forEach(file => {
                if (file.textContent.toLowerCase().includes(searchTerm)) {
                    file.classList.remove('hidden');
                    visibleCount++;
                    
                    // Show parent folders
                    let parent = file.parentElement;
                    while (parent && parent.id !== 'treeContainer') {
                        if (parent.classList.contains('folder-content')) {
                            parent.classList.add('open');
                            const toggle = parent.previousElementSibling?.querySelector('.folder-toggle');
                            if (toggle) toggle.classList.add('open');
                        }
                        if (parent.classList.contains('tree-item')) {
                            parent.classList.remove('hidden');
                        }
                        parent = parent.parentElement;
                    }
                }
            });
            
            // Hide folders with no visible files
            allFolders.forEach(folder => {
                const folderContent = folder.querySelector('.folder-content');
                if (folderContent) {
                    const visibleFiles = folderContent.querySelectorAll('.file-link:not(.hidden)');
                    if (visibleFiles.length === 0 && !hasVisibleSubfolders(folderContent)) {
                        folder.classList.add('hidden');
                    }
                }
            });
            
            if (visibleCount === 0) {
                document.getElementById('noResults').classList.remove('hidden');
            } else {
                document.getElementById('noResults').classList.add('hidden');
            }
        }
        
        function hasVisibleSubfolders(element) {
            const subfolders = element.querySelectorAll('.tree-item');
            for (let folder of subfolders) {
                if (!folder.classList.contains('hidden')) {
                    return true;
                }
            }
            return false;
        }
    </script>
</body>
</html>
"""

    return html


def render_tree(tree, prefix=""):
    """Recursively render the tree structure"""
    html = ""

    # Sort directories and files separately
    dirs = {k: v for k, v in tree.items() if k != "_files_" and isinstance(v, dict)}
    files = tree.get("_files_", [])

    # Render directories
    for dirname in sorted(dirs.keys()):
        html += '<div class="tree-item">\n'
        html += '<div onclick="toggleFolder(this)">\n'
        html += f'<span class="folder-toggle"><span class="folder-name">{dirname}</span></span>\n'
        html += "</div>\n"
        html += '<div class="folder-content">\n'
        html += render_tree(dirs[dirname], prefix + "  ")
        html += "</div>\n"
        html += "</div>\n"

    # Render files
    for filename, filepath in sorted(files):
        html += (
            f'<a href="{filepath}" class="file-link" target="_blank">{filename}</a>\n'
        )

    return html


def main():
    print("Scanning for HTML files...")
    files = collect_html_files()
    print(f"Found {len(files)} HTML files")

    print("Building directory tree...")
    tree = build_tree(files)

    print("Generating index.html...")
    html = generate_html(tree, files)

    with open("index.html", "w", encoding="utf-8") as f:
        f.write(html)

    print("✅ index.html generated successfully!")
    print(f"   Total files indexed: {len(files)}")
    print(f"   Favorites: {len(FAVORITES)}")


if __name__ == "__main__":
    main()

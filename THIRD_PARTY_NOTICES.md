# Third-party notices

`claude/skills/blender-hardsurface/` contains material adapted from
[TheLongSilence](https://github.com/achimala/TheLongSilence),
Copyright (c) 2026 Anshu Chimala, under the MIT License. Its original
[license](claude/skills/blender-hardsurface/LICENSE) is included alongside it.

Playwright Core is an external dependency under Apache-2.0; its license is
included in the installed package. Chromium and Blender are installed separately
and remain under their respective licenses.

The optional BlenderMCP installer downloads an add-on from
[ahujasid/blender-mcp](https://github.com/ahujasid/blender-mcp). It is not vendored
here. The installer pins a revision and verifies its SHA-256 before installation.

Sculta is an optional external program licensed under GPL-3.0.
`sculta-kit/install_sculta.py` downloads its pinned official release and
verifies the archive SHA-256. Sculta binaries and source are not vendored here.

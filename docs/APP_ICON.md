# IALP desktop icon

The editable mark is `app/static/ialp-icon.svg`: a forest-green rounded tile,
cream IA initials and a gold learning/AI spark. It extends the app's existing
IA identity without a font dependency.

`scripts/build_app_icon.py` renders that SVG's simple primitives into a 1024px
transparent PNG and a Windows ICO containing 16, 24, 32, 48, 64, 128 and 256px
images. Pillow is needed only for the build script, not for icon loading.

Run `powershell -NoProfile -File build.ps1 -SkipInstall` from the repository
after editing the vector. This regenerates the icon, runs tests and rebuilds
`dist-desktop/IALP.exe`. The EXE embeds the icon through `IALP.spec`, and
`desktop.py` supplies the bundled icon to the app window for source runs too.

Windows may cache the old icon for an existing shortcut. Recreate the shortcut
or choose `app/static/ialp-icon.ico` in its Properties > Change Icon dialog.

This local rebuild does not update the executable download on Vercel. Publish
the new guide/download bundle separately when desired; no tunnel is required.

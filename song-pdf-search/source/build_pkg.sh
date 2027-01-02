#!/bin/bash
# Makes the Mac installer from dist/Song PDF Search.app
set -euo pipefail
version=$(sed -n 's/^APP_VERSION = "\(.*\)"/\1/p' song_pdf_search.py)
rm -rf pkgroot out && mkdir -p pkgroot out
ditto "dist/Song PDF Search.app" "pkgroot/Song PDF Search.app"
pkgbuild --analyze --root pkgroot parts.plist
# Always install in Applications, even if another copy exists elsewhere.
plutil -replace 0.BundleIsRelocatable -bool NO parts.plist
pkgbuild --root pkgroot --component-plist parts.plist --install-location /Applications \
  --identifier io.github.blindryan.songpdfsearch --version "$version" app.pkg
cat > dist.xml <<XML
<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2">
  <title>Song PDF Search $version</title>
  <options customize="never" hostArchitectures="arm64,x86_64" require-scripts="false"/>
  <domains enable_localSystem="true"/>
  <volume-check><allowed-os-versions><os-version min="11.0"/></allowed-os-versions></volume-check>
  <choices-outline><line choice="app"/></choices-outline>
  <choice id="app"><pkg-ref id="io.github.blindryan.songpdfsearch"/></choice>
  <pkg-ref id="io.github.blindryan.songpdfsearch" version="$version">app.pkg</pkg-ref>
</installer-gui-script>
XML
productbuild --distribution dist.xml --package-path . out/Song-PDF-Search-Mac.pkg

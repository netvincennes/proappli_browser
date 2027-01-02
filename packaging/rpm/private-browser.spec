Name:           private-browser
Version:        %{pb_version}
Release:        1%{?dist}
Summary:        Privacy-first web browser with built-in Nostr (GTK/WebKit2GTK)
License:        GPL-3.0-or-later
URL:            https://github.com/netvincennes/proappli_browser
BuildArch:      noarch
Requires:       python3, python3-gobject, gtk3, webkit2gtk4.1, python3-cryptography
Recommends:     ffmpeg-free, yt-dlp, gstreamer1-plugin-libav, gstreamer1-plugins-bad-free, espeak-ng, libgomp, python3-websockets, python3-qrcode, python3-pillow
Source0:        private-browser-%{version}.tar.gz

%description
Private Browser is a free, local-first, privacy-oriented web browser:
no account, no telemetry, ad and tracker blocking, HTTPS-only, and
built-in Nostr (feed, direct messages, classifieds, zaps).

%prep
%setup -q

%build

%install
mkdir -p %{buildroot}/usr/share/private-browser %{buildroot}/usr/bin %{buildroot}/usr/share/applications
cp -a usr/share/private-browser/. %{buildroot}/usr/share/private-browser/
install -m 755 usr/bin/private-browser %{buildroot}/usr/bin/private-browser
install -m 644 usr/share/applications/private-browser.desktop %{buildroot}/usr/share/applications/private-browser.desktop
install -D -m 644 usr/share/mime/packages/private-browser-epubx.xml %{buildroot}/usr/share/mime/packages/private-browser-epubx.xml
for f in usr/share/private-browser/ui_linux/icons/private-browser-*.png; do
  s=$(basename "$f" .png); s=${s##*-}
  install -D -m 644 "$f" %{buildroot}/usr/share/icons/hicolor/${s}x${s}/apps/private-browser.png
done

%files
%license usr/share/private-browser/LICENSE
/usr/bin/private-browser
/usr/share/applications/private-browser.desktop
/usr/share/mime/packages/private-browser-epubx.xml
/usr/share/icons/hicolor/*/apps/private-browser.png
/usr/share/private-browser

%changelog
* Tue Dec 15 2026 ProAppli <contact@proappli.com> - 0.3.0-1
- Première bêta publique : corrections de sécurité, blocage dans les pages actif par défaut

Name:           private-browser
Version:        0.1.3
Release:        1
Summary:        Privacy-first local web browser (GTK/WebKit2GTK)
License:        AGPL-3.0-or-later
BuildArch:      noarch
Requires:       python3, python3-gobject, gtk3, webkit2gtk4.1
Source0:        private-browser-%{version}.tar.gz

%description
Private Browser is a local-first, privacy-oriented browser MVP.
Features include ad/tracker blocking, local RSS/news, web radios,
local bookmarks/history, themes, and Nostr/I2P identity scaffolding.

%prep
%setup -q

%build

%install
mkdir -p %{buildroot}/usr/share/private-browser
mkdir -p %{buildroot}/usr/bin
mkdir -p %{buildroot}/usr/share/applications
cp -a usr/share/private-browser/* %{buildroot}/usr/share/private-browser/
install -m 755 usr/bin/private-browser %{buildroot}/usr/bin/private-browser
install -m 644 usr/share/applications/private-browser.desktop %{buildroot}/usr/share/applications/private-browser.desktop

%files
/usr/bin/private-browser
/usr/share/applications/private-browser.desktop
/usr/share/private-browser

%changelog
* Fri Dec 11 2026 David J. CHEMLA <contact@proappli.com> - 0.1.3-1
- Forums/DM Nostr, pb://videos (PeerTube), mail client, UI/i18n updates, fixes

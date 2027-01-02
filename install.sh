#!/bin/sh
# Installs Rattle OS with Mello for the person who runs it, and starts Mello.
#
#   curl -fsSL https://raw.githubusercontent.com/abhinair7/RattleOS-Core/main/install.sh | sh
#
# It asks for no password and changes no setting of your computer. It writes:
#   ~/.rattleos           the program (RATTLEOS_APP puts it elsewhere)
#   ~/.local/bin/mello    a short way to start it again, unless something else of that name is there
# Your company's files are in ~/RattleOS. Mello makes that folder itself, and this script never touches it.
# Run the same line again to update. Everything is inside one function, so a half-downloaded script does nothing.
set -eu

main() {
  app="${RATTLEOS_APP:-$HOME/.rattleos}"
  from="${RATTLEOS_FROM:-https://github.com/abhinair7/RattleOS-Core/archive/refs/heads/main.tar.gz}"
  say() { printf '%s\n' "$*"; }
  stop() { printf '%s\n' "$*" >&2; exit 1; }

  system="$(uname -s) $(uname -m)"
  if [ "$system" != "Darwin arm64" ] && ! command -v cargo >/dev/null 2>&1; then
    stop "Mello comes ready to run on Macs with Apple silicon. Here it has to be built, which needs Rust: https://rustup.rs
Install that and run this line again. Nothing was changed."
  fi
  py="$(command -v python3 || true)"
  # A new Mac has a python3 that only opens Apple's installer.
  if [ -z "$py" ] || { [ "$py" = /usr/bin/python3 ] && [ "${system%% *}" = Darwin ] && ! xcode-select -p >/dev/null 2>&1; }; then
    stop "Mello needs Python 3.9 or newer. On a Mac, type this, and when it has finished run this line again:
  xcode-select --install"
  fi
  "$py" -c 'import sys; sys.exit(sys.version_info < (3, 9))' || stop "Mello needs Python 3.9 or newer, and $py is older. Nothing was changed."
  if [ -e "$app" ] && [ ! -f "$app/.installed" ]; then
    stop "There is already something at $app that this script didn't make. Move it, or choose another folder with RATTLEOS_APP."
  fi

  mkdir -p "$(dirname "$app")"
  new="$(mktemp -d "$app.new.XXXXXX")"
  trap 'rm -rf "$new"' EXIT
  say "Fetching Rattle OS."
  curl -fsSL "$from" -o "$new/source.tar.gz" || stop "The download didn't work. Nothing was changed."
  tar -xzf "$new/source.tar.gz" -C "$new" --strip-components=1 || stop "What came down couldn't be opened. Nothing was changed."
  rm "$new/source.tar.gz"
  [ -f "$new/launch.py" ] || stop "What came down isn't Rattle OS. Nothing was changed."
  : > "$new/.installed"
  if [ -d "$app" ]; then
    # Keep what was built or fetched on this computer.
    for kept in .build .tools; do
      if [ -d "$app/$kept" ] && [ ! -e "$new/$kept" ]; then mv "$app/$kept" "$new/$kept"; fi
    done
    mv "$app" "$app.old.$$"
    mv "$new" "$app"
    rm -rf "$app.old.$$"
  else
    mv "$new" "$app"
  fi
  trap - EXIT

  again="$HOME/.local/bin/mello"
  if [ ! -e "$again" ] || grep -q '^# Starts Mello (Rattle OS)' "$again" 2>/dev/null; then
    mkdir -p "$HOME/.local/bin"
    printf '#!/bin/sh\n# Starts Mello (Rattle OS).\nexec "%s" "%s/launch.py" "$@"\n' "$py" "$app" > "$again"
    chmod 755 "$again"
    case ":$PATH:" in *":$HOME/.local/bin:"*) again=mello ;; esac
  else
    again="$py $app/launch.py"
  fi
  say "Rattle OS is in $app. Your company's files will be in $HOME/RattleOS."
  say "To start it another time: $again"
  if [ -n "${RATTLEOS_NO_START:-}" ]; then return 0; fi
  say "Starting Mello. Leave this window open. Control-C stops it."
  exec "$py" "$app/launch.py" "$@"
}

main "$@"

#!/bin/sh
# Sapphire Avatar: the robot's half of Jibo Avatar. Runs on the robot:
#   sh install.sh check           look only, change nothing
#   sh install.sh apply [pc]      install or update the skill ([pc]: address of the computer with Sapphire, if he cannot find it)
#   sh install.sh undo            take the skill off again
# What it changes: one new folder in Jibo's Skills, one permission in /etc/asound.conf (backed up first), one backup folder
# in /var/jibo, with [pc] /var/jibo/sapphire-avatar.json, and on 2018 software two open source GStreamer plugins that his
# live video needs. No other skill, service or setting is changed.
VERSION=$(sed -n 's/^ *"version": *"\([^"]*\)".*/\1/p' "$(dirname "$0")/skill/package.json" 2>/dev/null | head -n 1)
MODE=${1:-check}
PC=$2
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$JIBO_TEST_ROOT                       # empty on a robot; only used to test on copies
NAME=sapphire-avatar
SKILLS=$ROOT/opt/jibo/Jibo/Skills
DEST=$SKILLS/$NAME
NEW=$ROOT/opt/jibo/.$NAME.new              # built here (same disk, outside Skills), then moved into place in one step
OLD=$ROOT/opt/jibo/.$NAME.old
BK=$ROOT/var/jibo/$NAME-backup
PCFILE=$ROOT/var/jibo/$NAME.json
ASOUND=$ROOT/etc/asound.conf
PENDING=$ROOT/tmp/$NAME.restart            # /tmp is emptied when Jibo restarts

say() { echo "$*"; }
die() { echo "STOPPED: $*"; exit 1; }
version_of() { sed -n 's/^ *"version": *"\([^"]*\)".*/\1/p' "$1/package.json" 2>/dev/null | head -n 1; }

case "$MODE" in check|apply|undo) ;; *) die "use: check, apply or undo" ;; esac
[ -n "$VERSION" ] && [ -f "$HERE/skill/index.js" ] || die "the package is incomplete. Nothing was changed."
[ -d "$SKILLS" ] || die "no Skills folder at $SKILLS: is this a Jibo? Nothing was changed."
case "$PC" in *[!A-Za-z0-9.:-]*) die "'$PC' is not an address. Nothing was changed." ;; esac

# Jibo's SDK is not in this package: every Jibo already has it, inside his own skills. Any version will do that has what the
# skill uses; what is missing is named. Run for real on SDK 13 (2018) and 15 (2019). His main skill first, then any other.
sdk_lacks() {                              # $1 = a node_modules folder; prints what the skill would miss
  [ -f "$1/jibo/package.json" ] || { echo "Jibo's SDK"; return; }
  [ -f "$1/jibo-anim-db-animations/animdb.json" ] || echo "animations"
  [ -f "$1/ws/package.json" ] || echo "websockets"
  has() { grep -qF "$2" "$1" 2>/dev/null; }
  E=$1/jibo-expression-client/lib/jibo-expression-client.js
  for w in indexRobot acquireTarget centerRobot setAttentionMode; do has "$E" "$w" || { echo "motors"; break; }; done
  has "$E" setLEDColor || echo "light ring"
  has "$1/jibo/lib/jibo.js" PlayAnimation || echo "eye and gestures"
  has "$1/jibo-service-clients/lib/jibo-service-clients.js" getTouchState || echo "head touch"
}
sdk_ok() { [ -z "$(sdk_lacks "$1")" ]; }
tested() { case "$(version_of "$SDK/jibo")" in 13.*|15.*) return 0 ;; *) return 1 ;; esac; }
no_go() {
  N=$SKILLS/@be/be/node_modules; V=$(version_of "$N/jibo")
  die "this Jibo's software (SDK ${V:-unknown}) does not have what the skill needs: $(sdk_lacks "$N" | tr '\n' ',' | sed 's/,$//; s/,/, /g'). Nothing was changed."
}
SDK=
for d in "$SKILLS/@be/be/node_modules" "$SKILLS"/*/node_modules; do
  [ "$d" = "$DEST/node_modules" ] && continue
  if sdk_ok "$d"; then SDK=$d; break; fi
done

# open = the skill may use the microphone; closed = it needs our two lines; unknown = not a file we know
mic_state() {
  [ -f "$ASOUND" ] || { echo unknown; return; }
  awk '/^[ \t]*pcm\.as_sink[ \t]*\{/ {b=1; k=0; p=0}
       b && /^[ \t]*ipc_key[ \t]/ {k=1}
       b && /^[ \t]*ipc_perm[ \t]+0?66[0-9]/ {p=1}
       b && /^\}/ {print (p ? "open" : k ? "closed" : "unknown"); f=1; exit}
       END {if (!f) print "unknown"}' "$ASOUND"
}
mic_patched() {
  awk '/^[ \t]*pcm\.as_sink[ \t]*\{/ {b=1} b && /^\}/ {b=0} {print}
       b && /^[ \t]*ipc_key[ \t]/ {print "    ipc_gid audio"; print "    ipc_perm 0660"; b=0}' "$1"
}

# the setting is read when Jibo starts: really open the microphone as the skill's user for a second (nothing is kept)
mic_waits() {
  [ -n "$ROOT" ] && return 1
  su jibo-skill -c "arecord -q -D as_sink -f S16_LE -r 16000 -c 2 -t raw -d 1" 2>/dev/null >/dev/null && return 1
  return 0
}
running() {
  [ -n "$ROOT" ] && return 1
  for c in /proc/[0-9]*/cmdline; do
    tr '\0' ' ' < "$c" 2>/dev/null | grep -q "Skills/$NAME" && return 0
  done
  curl -s -m 5 http://127.0.0.1:8585/skill/list 2>/dev/null | tr '{' '\n' | grep "\"name\":\"$NAME\"" | grep -q '"running":true'
}
# the announcement of the plugin is an incoming UDP message; in most modes Jibo's firewall refuses those
firewalled() { [ -z "$ROOT" ] && iptables -S INPUT 2>/dev/null | grep -qE -- '-j (REJECT|DROP)|^-P INPUT DROP'; }

MP= ; WAS_RO= ; BUSY=
open_disk() {                              # $1 = a file on the disk to open for writing; closed again on any exit
  [ -n "$ROOT" ] && return 0
  MP=$(df -P "$1" | awk 'NR==2{print $6}')
  awk -v m="$MP" '$2==m{o=$4} END{exit !(o ~ /^ro(,|$)/)}' /proc/mounts && WAS_RO=1
  [ -z "$WAS_RO" ] || mount -o remount,rw "$MP" || { WAS_RO= ; return 1; }
}
close_disk() {
  sync
  [ -n "$WAS_RO" ] || return 0
  WAS_RO=
  mount -o remount,ro "$MP" 2>/dev/null || BUSY=$MP      # a service still has a removed file open
}
put_asound() {                             # $1 = the new file; switched in one step
  open_disk "$ASOUND" || return 1
  cp "$1" "$ASOUND.new" && chmod 644 "$ASOUND.new" && cmp -s "$1" "$ASOUND.new" && sync && mv -f "$ASOUND.new" "$ASOUND"
  R=$?; [ $R = 0 ] || rm -f "$ASOUND.new"
  close_disk; return $R
}
same_files() {                             # every file of ours is there, unchanged
  (cd "$HERE/skill" && find . -type f) | while read -r f; do cmp -s "$HERE/skill/$f" "$1/$f" || echo "$f"; done | grep -q . && return 1
  return 0
}
# Live video: 2019 software streams by itself; 2018 software can too, but lacks two plugins of its GStreamer 1.8.2
#   own = nothing to do; ready = the plugins are there; missing = apply adds them; photos = not possible here
GST=$ROOT/usr/lib/gstreamer-1.0
GSTLIST=$BK/gstreamer.added
video_state() {
  L=$ROOT/usr/lib/libJiboMediaService.so
  [ -n "$ROOT" ] || L=$(ldd /usr/local/bin/jibo-lps-service 2>/dev/null | awk '/libJiboMediaService/ {print $3}')
  [ -f "$L" ] || { echo photos; return; }
  grep -aq '/media/streaming/start' "$L" && { echo own; return; }
  grep -aq '/media/stream/' "$L" || { echo photos; return; }
  [ -f "$GST/libgstmatroska.so" ] && [ -f "$GST/libgstvorbis.so" ] && { echo ready; return; }
  [ -f "$ROOT/usr/lib/libgstreamer-1.0.so.0.802.0" ] && [ -f "$HERE/gst/libgstmatroska.so" ] || { echo photos; return; }
  ls "$ROOT"/usr/share/gstreamer-1.0/registry.* >/dev/null 2>&1 && { echo photos; return; }     # a fixed plugin list: not ours to change
  echo missing
}
gst_works() { [ -n "$ROOT" ] || { gst-inspect-1.0 webmmux && gst-inspect-1.0 vorbisenc; } >/dev/null 2>&1; }
gst_remove() {                             # only files we added that are still ours
  [ -f "$GSTLIST" ] || return 0
  open_disk "$GST" || return 1
  while read -r sum f; do
    [ "$(md5sum "$GST/$f" 2>/dev/null | awk '{print $1}')" = "$sum" ] && rm -f "$GST/$f"
  done < "$GSTLIST"
  close_disk; rm -f "$GSTLIST"
}
gst_add() {
  for f in libgstmatroska.so libgstvorbis.so; do
    [ -f "$GST/$f" ] || echo "$(md5sum "$HERE/gst/$f" | awk '{print $1}') $f"
  done > "$GSTLIST.new"
  cat "$GSTLIST.new" >> "$GSTLIST" || return 1
  open_disk "$GST" || return 1
  R=0
  while read -r sum f; do
    cp "$HERE/gst/$f" "$GST/.$f.new" && chmod 755 "$GST/.$f.new" && cmp -s "$HERE/gst/$f" "$GST/.$f.new" \
      && mv -f "$GST/.$f.new" "$GST/$f" || { rm -f "$GST/.$f.new"; R=1; break; }
  done < "$GSTLIST.new"
  rm -f "$GSTLIST.new"
  close_disk
  [ $R = 0 ] && gst_works
}
leave() { rm -rf "$NEW"; close_disk; }

MIC=$(mic_state)
HAVE=$(version_of "$DEST")
VIDEO=$(video_state)

case "$MODE" in
check)
  say "Sapphire Avatar $VERSION: check only, nothing is changed"
  say "  robot:       $(hostname)"
  if [ -n "$SDK" ]; then say "  SDK:         $(version_of "$SDK/jibo"), in $(dirname "$SDK" | sed "s|^$SKILLS/||")"
  else say "  SDK:         $(version_of "$SKILLS/@be/be/node_modules/jibo"): not enough for the skill"; fi
  case $MIC in
    open)   if mic_waits; then say "  microphone:  switched on at the next start: RESTART JIBO once"; else say "  microphone:  skills may use it"; fi ;;
    closed) say "  microphone:  apply will allow skills to use it" ;;
    *)      say "  microphone:  unknown sound settings: Jibo will speak and move, but not hear you" ;;
  esac
  case $VIDEO in
    own|ready) say "  live video:  yes" ;;
    missing)   say "  live video:  apply will add two open source GStreamer plugins that this older software lacks" ;;
    *)         say "  live video:  not on this software: photos one after another instead" ;;
  esac
  if [ -f "$PCFILE" ]; then say "  computer:    $(sed -n 's/.*"pc": *"\([^"]*\)".*/\1/p' "$PCFILE")"
  elif firewalled; then say "  computer:    his firewall hides it; apply will write down the address of this computer"
  else say "  computer:    Jibo will find it by himself"; fi
  if [ -z "$HAVE" ]; then say "  skill:       not installed"
  elif same_files "$DEST"; then say "  skill:       $HAVE is installed"
  else say "  skill:       $HAVE is installed; apply will replace it with $VERSION"; fi
  running && say "  now:         the skill is running: stop it before apply or undo"
  [ -f "$PENDING" ] && say "  restart:     Jibo has to be restarted once"
  [ -n "$SDK" ] || no_go
  tested || say "  note:        everything the skill needs is here, but nobody has tried it on this version yet"
  say "OK: ready."
  ;;

apply)
  [ -n "$SDK" ] || no_go
  running && die "Sapphire Avatar is running. Press Stop on http://<robot>:8779, then run apply again. Nothing was changed."
  FREE=$(df -Pk "$SKILLS" | awk 'NR==2{print $4}')
  [ "$FREE" -gt 51200 ] || die "less than 50 MB free on Jibo's disk. Nothing was changed."
  mkdir -p "$BK" || die "could not make the backup folder. Nothing was changed."

  # 1. build the whole skill beside the Skills folder. The SDK is hard-linked: no space used, nothing of his changed.
  #    Never chown or chmod inside node_modules: those files are his main skill's own.
  trap leave EXIT
  trap 'exit 1' INT TERM HUP
  rm -rf "$NEW"
  mkdir -p "$NEW/node_modules" && cp -R "$HERE/skill/." "$NEW/" || die "could not copy the skill. Nothing was changed."
  find "$NEW" -type d -exec chmod 755 {} \;
  find "$NEW" -type f -exec chmod 644 {} \;
  mkdir -p "$NEW/animations/live" && { [ -n "$ROOT" ] || chown jibo-skill "$NEW/animations/live"; } \
    || die "could not prepare the skill's folder. Nothing was changed."
  same_files "$NEW" || die "the copy of the skill is not complete. Nothing was changed."
  say "Linking Jibo's own SDK (a few seconds)..."
  for m in "$SDK"/* "$SDK"/.[!.]*; do
    [ -e "$m" ] || continue
    case "$(basename "$m")" in @be|@phoenix|.bin) continue ;; esac     # his main skill's parts, not the SDK
    cp -al "$m" "$NEW/node_modules/" || die "could not link Jibo's SDK. Nothing was changed."
  done
  sdk_ok "$NEW/node_modules" || die "the linked SDK is not complete. Nothing was changed."

  # 2. the one sound permission
  if [ "$MIC" = closed ]; then
    [ -f "$BK/asound.conf" ] || { cp -p "$ASOUND" "$BK/asound.conf.part" && cmp -s "$ASOUND" "$BK/asound.conf.part" \
      && mv "$BK/asound.conf.part" "$BK/asound.conf"; } || die "could not back up asound.conf. Nothing was changed."
    mic_patched "$ASOUND" > "$BK/asound.conf.ours"
    [ "$(wc -l < "$BK/asound.conf.ours")" -eq "$(($(wc -l < "$ASOUND") + 2))" ] || die "asound.conf could not be prepared. Nothing was changed."
    put_asound "$BK/asound.conf.ours" || die "asound.conf could not be written. Nothing else was changed."
    MIC=$(mic_state)
    [ "$MIC" = open ] || die "the microphone permission did not take. Run undo."
    : > "$PENDING"
    say "Microphone: skills may use it now (backup: $BK/asound.conf)"
  fi

  # 2b. 2018 software: what his live video lacks. Without it the skill still works, with photos.
  if [ "$VIDEO" = missing ]; then
    if gst_add; then
      : > "$PENDING"
      say "Live video: the two GStreamer plugins are in (undo takes them off)"
    else
      gst_remove; say "NOTE: the plugins for live video did not work here and were taken off again. Live video will be photos."
    fi
  fi

  # 3. switch: the old one aside, the new one in
  rm -rf "$OLD"
  if [ -d "$DEST" ]; then
    rm -rf "$BK/previous"; mkdir -p "$BK/previous"
    (cd "$DEST" && tar cf - --exclude=./node_modules --exclude=./animations/live .) | (cd "$BK/previous" && tar xf -) \
      || die "could not back up the skill that is there. It was not touched."
    mv "$DEST" "$OLD" || die "could not move the old version. It was not touched."
  fi
  mv "$NEW" "$DEST" || { [ ! -d "$OLD" ] || mv "$OLD" "$DEST"; die "could not put the skill in place."; }
  rm -rf "$OLD"; sync
  same_files "$DEST" && sdk_ok "$DEST/node_modules" || die "the result does not check out. Run undo."

  # 4. where the computer is, only when he cannot find it himself or it was given
  if [ -z "$PC" ] && [ ! -f "$PCFILE" ] && firewalled; then PC=${SSH_CLIENT%% *}; fi
  if [ -n "$PC" ]; then
    echo "{\"pc\": \"$PC\"}" > "$PCFILE" && chmod 644 "$PCFILE"
    say "Computer with Sapphire: $PC (run apply <address> again if it changes)"
  fi
  [ -n "$HAVE" ] && [ "$HAVE" != "$VERSION" ] && say "Updated from $HAVE to $VERSION."
  [ "$MIC" = open ] || say "NOTE: Jibo's sound settings are not ones this package knows. He will not hear you."
  if [ -f "$PENDING" ] || [ -z "$HAVE" ]; then
    say "DONE: Sapphire Avatar $VERSION is installed. Now RESTART JIBO once, then press Launch on http://<robot>:8779."
  else
    say "DONE: Sapphire Avatar $VERSION is installed. Press Launch on http://<robot>:8779."
  fi
  ;;

undo)
  running && die "Sapphire Avatar is running. Press Stop on http://<robot>:8779, then run undo again. Nothing was changed."
  [ -d "$DEST" ] || [ -f "$BK/asound.conf" ] || [ -f "$GSTLIST" ] || die "Sapphire Avatar is not installed. Nothing was changed."
  if [ -f "$GSTLIST" ]; then
    gst_remove || die "the plugins for live video could not be taken off. Run undo again."
    say "Live video plugins: taken off"
  fi
  if [ -f "$BK/asound.conf" ]; then
    if cmp -s "$ASOUND" "$BK/asound.conf.ours"; then
      put_asound "$BK/asound.conf" && cmp -s "$ASOUND" "$BK/asound.conf" || die "asound.conf could not be put back. Run undo again."
      rm -f "$BK/asound.conf" "$BK/asound.conf.ours"
      say "Sound settings: put back (they take effect after a restart)"
    elif ! cmp -s "$ASOUND" "$BK/asound.conf"; then
      say "NOTE: asound.conf was changed by something else since; it stays as it is. The original is $BK/asound.conf."
    fi
  fi
  rm -rf "$DEST" "$NEW" "$OLD"; rm -f "$PCFILE" "$PENDING"; sync
  [ -d "$DEST" ] && die "the skill's folder could not be removed. Run undo again."
  rm -rf "$BK/previous"; rmdir "$BK" 2>/dev/null
  say "DONE: Sapphire Avatar is off this Jibo. Restart him once."
  ;;
esac
[ -z "$BUSY" ] || say "The restart matters: until then Jibo's system disk stays writable, because he still has a file open. That is harmless."
exit 0

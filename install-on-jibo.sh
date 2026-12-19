#!/bin/sh
# Sapphire Avatar for Jibo, for macOS and Linux:
#   sh install-on-jibo.sh <robot ip> [check|apply|undo] [address of the computer with Sapphire]
IP=$1; CMD=${2:-check}; PC=$3
case "$CMD" in check|apply|undo) ;; *) IP= ;; esac
case "$PC" in *[!A-Za-z0-9.:-]*) IP= ;; esac
[ -n "$IP" ] || { echo "use: sh install-on-jibo.sh <robot ip> [check|apply|undo] [address of the computer with Sapphire]"; exit 1; }
cd "$(dirname "$0")" || exit 1
[ -f robot/sapphire-avatar.tar.gz ] || { echo "robot/sapphire-avatar.tar.gz is missing. Unzip the whole folder first."; exit 1; }
D=/tmp/jibo-avatar-install
ssh "root@$IP" "rm -rf $D; mkdir $D && gzip -dc | tar xf - -C $D && sh $D/install.sh $CMD $PC; R=\$?; rm -rf $D; exit \$R" < robot/sapphire-avatar.tar.gz

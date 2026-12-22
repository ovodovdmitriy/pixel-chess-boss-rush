#!/bin/sh
set -eu
iptables -F INPUT
iptables -F OUTPUT
iptables -F FORWARD
iptables -P INPUT DROP
iptables -P OUTPUT DROP
iptables -P FORWARD DROP
iptables -A INPUT -i lo -j ACCEPT
iptables -A OUTPUT -o lo -j ACCEPT
iptables -A INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -A OUTPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
iptables -A INPUT -s 172.28.12.2 -p tcp --dport 8000 -j ACCEPT
iptables -A OUTPUT -d 172.28.13.2 -p tcp --dport 5432 -j ACCEPT
iptables -A OUTPUT -d 172.28.14.2 -p tcp --dport 8001 -j ACCEPT
iptables -A OUTPUT -d 172.28.15.2 -p tcp --dport 6379 -j ACCEPT
# IPv6 не используется в сетях проекта; политика на случай наличия IPv6.
if ip6tables -L >/dev/null 2>&1; then
ip6tables -P INPUT DROP
ip6tables -P OUTPUT DROP
ip6tables -P FORWARD DROP
ip6tables -A INPUT -i lo -j ACCEPT
ip6tables -A OUTPUT -o lo -j ACCEPT
fi
iptables -A INPUT -s 172.28.12.3 -p tcp --dport 9108 -j ACCEPT
iptables -A INPUT -s 172.28.12.3 -p tcp --dport 9109 -j ACCEPT
touch /ready
exec python3 /firewall_metrics.py

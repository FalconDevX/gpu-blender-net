#!/bin/bash
# Jednorazowo na VPS (Ubuntu/Debian, root): strona HTTPS, która przekazuje wszystko tunelem do mastera.
# bash instaluj.sh ADRES "KLUCZ PUBLICZNY SSH"      np. bash instaluj.sh 1-2-3-4.sslip.io "ssh-ed25519 AAAA... farma"
set -euo pipefail
ADRES=${1:?podaj adres}; KLUCZ=${2:?podaj klucz publiczny}
[[ $ADRES =~ ^[A-Za-z0-9.-]+$ ]] || { echo "Zły adres"; exit 1; }
[[ $KLUCZ =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+(\ [A-Za-z0-9._@-]+)?$ ]] || { echo "Zły klucz"; exit 1; }
if ss -Htlnp '( sport = :80 or sport = :443 )' | grep -v caddy; then echo "Port 80 lub 443 jest już zajęty, nic nie zmieniam"; exit 1; fi
if [ -f /etc/caddy/Caddyfile ] && ! grep -q "farma-blender" /etc/caddy/Caddyfile; then echo "Caddy ma już inną konfigurację, nic nie zmieniam"; exit 1; fi

command -v caddy >/dev/null || { apt-get update -q; DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends caddy; }

# konto tylko do tunelu: bez powłoki, bez hasła, wolno mu wystawić jeden lokalny port
id farma >/dev/null 2>&1 || useradd --create-home --shell /usr/sbin/nologin farma
install -d -m 700 -o farma -g farma /home/farma/.ssh
echo "restrict,port-forwarding,permitlisten=\"127.0.0.1:8765\",permitopen=\"127.0.0.1:1\" $KLUCZ" > /home/farma/.ssh/authorized_keys
chown farma:farma /home/farma/.ssh/authorized_keys; chmod 600 /home/farma/.ssh/authorized_keys
usermod -p '*' farma

# urwany tunel ma zwolnić port po 45 s, inaczej master nie mógłby się połączyć ponownie
cat > /etc/ssh/sshd_config.d/90-farma.conf <<'K'
Match User farma
    ClientAliveInterval 15
    ClientAliveCountMax 3
    PasswordAuthentication no
Match all
K
sshd -t || { rm /etc/ssh/sshd_config.d/90-farma.conf; echo "sshd nie przyjął ustawień, cofnięte"; exit 1; }
systemctl reload ssh

cat > /etc/caddy/Caddyfile <<K
# farma-blender
$ADRES {
	reverse_proxy 127.0.0.1:8765
}
K
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
systemctl enable --now caddy
systemctl reload-or-restart caddy
echo "Gotowe: https://$ADRES"

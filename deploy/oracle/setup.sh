#!/usr/bin/env bash
# Prepara uma VM Ubuntu ARM da Oracle Cloud (Always Free) e sobe o
# PartiturasWeb com Docker Compose + Caddy.
#
# Uso na VM (como usuário ubuntu, com sudo):
#   git clone https://github.com/GutoZambon/Partituraweb.git
#   cd Partituraweb/deploy/oracle
#   cp .env.example .env   # opcional: ajuste DOMAIN
#   bash setup.sh
#
# Idempotente: pode rodar de novo para atualizar.
set -euo pipefail

cd "$(dirname "$0")"

echo "==> Arquitetura: $(uname -m) (esperado: aarch64)"
if [ "$(uname -m)" != "aarch64" ]; then
  echo "AVISO: esta VM não é ARM. A imagem também roda em x86_64," >&2
  echo "mas a VM Always Free generosa da Oracle é a Ampere A1 (ARM)." >&2
fi

# 1. Docker Engine + Compose plugin (repositório oficial).
if ! command -v docker >/dev/null 2>&1; then
  echo "==> Instalando Docker..."
  sudo apt-get update
  sudo apt-get install -y ca-certificates curl git
  sudo install -m 0755 -d /etc/apt/keyrings
  sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
    -o /etc/apt/keyrings/docker.asc
  sudo chmod a+r /etc/apt/keyrings/docker.asc
  # shellcheck disable=SC1091
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
  sudo apt-get update
  sudo apt-get install -y docker-ce docker-ce-cli containerd.io \
    docker-buildx-plugin docker-compose-plugin
  sudo usermod -aG docker "$USER"
  echo "    (grupo docker aplicado; se o compose falhar por permissão,"
  echo "     saia e entre de novo no SSH e rode o script outra vez)"
fi

# 2. Firewall do host: a imagem Ubuntu da Oracle traz iptables com
#    REJECT no fim da cadeia INPUT. Sem abrir 80/443 aqui, o site não
#    responde mesmo com a Security List da VCN liberada.
echo "==> Abrindo 80/443 no firewall do host..."
for port in 80 443; do
  if ! sudo iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null; then
    # Insere antes da regra REJECT final.
    sudo iptables -I INPUT -p tcp --dport "$port" -j ACCEPT
  fi
done
# Persiste entre reboots (pacote da própria imagem Oracle/Ubuntu).
if command -v netfilter-persistent >/dev/null 2>&1; then
  sudo netfilter-persistent save >/dev/null || true
elif [ -d /etc/iptables ]; then
  sudo sh -c 'iptables-save > /etc/iptables/rules.v4' || true
fi

# 3. Sobe/atualiza os contêineres.
echo "==> Baixando imagem e subindo o PartiturasWeb..."
# sudo porque o grupo docker pode ainda não valer nesta sessão.
sudo docker compose pull
sudo docker compose up -d

echo "==> Esperando o healthcheck..."
for _ in $(seq 1 30); do
  if curl -fsS http://127.0.0.1/api/health >/dev/null 2>&1; then
    echo "OK: app respondendo em http://127.0.0.1/api/health"
    sudo docker compose ps
    exit 0
  fi
  sleep 5
done

echo "ERRO: o app não respondeu em ~2,5 min. Logs:" >&2
sudo docker compose logs --tail=50 app >&2
exit 1

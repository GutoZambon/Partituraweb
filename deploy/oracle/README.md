# PartiturasWeb na Oracle Cloud Always Free (custo zero)

A VM ARM gratuita da Oracle (Ampere A1: **2 OCPU + 12 GB de RAM**,
200 GB de disco, 10 TB de tráfego/mês, sem prazo) roda o app inteiro —
Node, Python/music21, Audiveris, MuseScore 3 e 4 — com folga. A imagem
Docker é multi-arquitetura e já vem publicada pelo GitHub Actions em
`ghcr.io/gutozambon/partituraweb:latest`; na VM é só baixar e subir.

## 1. Criar a conta e a VM (uma vez)

1. Conta em <https://www.oracle.com/cloud/free/> — pede cartão para
   verificar identidade, mas os recursos **Always Free** não são
   cobrados. Não faça upgrade para Pay As You Go.
2. **Home region**: escolha **Brazil East (São Paulo)**. Ela não pode
   ser trocada depois, e os recursos gratuitos só existem nela.
3. Console → **Compute → Instances → Create instance**:
   - Image: **Canonical Ubuntu 24.04** (aarch64).
   - Shape: **Ampere → VM.Standard.A1.Flex**, com **2 OCPU** e
     **12 GB** de memória. Confira o selo **Always Free** na tela —
     passar disso torna a VM cobrável (ou ela é apagada no fim do
     trial).
   - Boot volume: 50–100 GB (o teto gratuito é 200 GB somando tudo).
   - Adicione sua chave SSH pública.
   - Se der **"Out of host capacity"**, é falta temporária de VM ARM
     gratuita na região: tente outro availability domain, um shape
     menor (1 OCPU/6 GB, dá para redimensionar depois) ou de novo em
     outro horário.
4. Liberar HTTP/HTTPS na rede: **Networking → Virtual Cloud Networks
   → sua VCN → Security Lists → Default** → Add Ingress Rules:
   - Source `0.0.0.0/0`, TCP, destination port **80**
   - Source `0.0.0.0/0`, TCP, destination port **443**

   (A porta 22 do SSH já vem liberada.)

## 2. Subir o app

```bash
ssh ubuntu@<IP-da-VM>
git clone https://github.com/GutoZambon/Partituraweb.git
cd Partituraweb/deploy/oracle
cp .env.example .env
bash setup.sh
```

O `setup.sh` instala o Docker, abre 80/443 no firewall do host (a
imagem Ubuntu da Oracle bloqueia por iptables mesmo com a Security
List liberada), baixa a imagem e sobe app + Caddy, esperando o
healthcheck responder. Sem domínio, o app fica em `http://<IP-da-VM>`.

## 3. HTTPS com domínio (opcional, recomendado)

Qualquer domínio serve; um subdomínio gratuito do
[DuckDNS](https://www.duckdns.org) também. Aponte um registro **A**
para o IP da VM, ponha no `.env`:

```bash
DOMAIN=partituras.duckdns.org
```

e rode `bash setup.sh` de novo — o Caddy emite o certificado Let's
Encrypt e redireciona HTTP → HTTPS sozinho.

## Atualizar

Cada push na `main` publica uma imagem nova. Na VM:

```bash
cd Partituraweb && git pull
cd deploy/oracle && bash setup.sh
```

## Avisos honestos

- **Instância ociosa pode ser recolhida**: a Oracle pode reclamar VM
  Always Free com CPU/rede/memória abaixo de 20% por 7 dias. Com uso
  esporádico de fanfarra isso é um risco real; o app é stateless
  (nada fica gravado na VM), então recriar é repetir o passo 2.
- **Não passe dos limites Always Free** (2 OCPU/12 GB no total de A1,
  200 GB de volumes). Sem upgrade para PAYG, a Oracle não cobra —
  ela desliga o que passar.
- O primeiro processamento depois de um reboot demora um pouco mais
  (JVM/Audiveris aquecendo); o healthcheck já cobre a subida.

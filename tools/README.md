# SIA Client Tools

Outils en ligne de commande pour tester et interagir avec le protocole SIA.

## 📦 Contenu

- **`sia_server.py`** - Serveur SIA de test
- **`sia_client_cli.py`** - Client SIA interactif en ligne de commande

---

## 🖥️ sia_server.py

Serveur SIA de test qui simule le comportement d'un serveur de réception d'alarme Somfy.

### Fonctionnalités

- ✅ Accepte les connexions TCP multiples
- ✅ Parse les messages SIA (heartbeat, events)
- ✅ Répond avec des ACK conformes au protocole
- ✅ Mode `--max-acks` pour tester le comportement max-acks
- ✅ Logs détaillés de tous les messages

### Usage

```bash
# Mode normal - répond à tous les messages
python3 tools/sia_server.py <port>

# Mode max-acks - arrête d'ACKer après N messages (teste timeout ACK)
python3 tools/sia_server.py <port> --max-acks <N>
```

### Exemples

```bash
# Serveur principal sur port 10015
python3 tools/sia_server.py 10015

# Serveur backup sur port 10016
python3 tools/sia_server.py 10016

# Serveur qui répond seulement aux 5 premiers messages
python3 tools/sia_server.py 10015 --max-acks 5
```

### Logs

Le serveur affiche :
- Connexions/déconnexions clients
- Messages reçus (type, séquence, contenu)
- ACKs envoyés
- Compteur d'ACKs (en mode max-acks)

---

## 💬 sia_client_cli.py

Client SIA interactif en ligne de commande pour envoyer des événements à un serveur.

### Fonctionnalités

- ✅ Mode interactif avec prompt
- ✅ Mode batch (envoie et quitte)
- ✅ Support de tous les codes SIA
- ✅ Gestion des zones pour les événements zonés
- ✅ Confirmation ACK pour chaque message

### Usage

```bash
# Mode interactif
python3 tools/sia_client_cli.py <host> <port> <device_id>

# Envoyer un événement et quitter
python3 tools/sia_client_cli.py <host> <port> <device_id> --send <EVENT>

# Envoyer plusieurs événements
python3 tools/sia_client_cli.py <host> <port> <device_id> --send <EVENT1> <EVENT2> ...

# Lister les codes disponibles
python3 tools/sia_client_cli.py --list
```

### Exemples

#### Mode interactif

```bash
$ python3 tools/sia_client_cli.py 192.168.1.100 10015 6652

🔌 Connecting to 192.168.1.100:10015 (device 6652)...
✅ Connected to 192.168.1.100:10015

======================================================================
SIA Client - Interactive Mode
======================================================================
Commands:
  list         - Show available event codes
  send <code>  - Send event (e.g., send NCL)
  quit         - Exit
======================================================================

sia> send NCL
📤 Sending NCL (Close/Arm)
✅ Event sent and ACKed

sia> send NBA
  Zone number (optional, press Enter to skip): 1
📤 Sending NBA (Burglary alarm) zone 1
✅ Event sent and ACKed

sia> list
======================================================================
Available SIA Event Codes
======================================================================
Code     Description                         Zone Required
----------------------------------------------------------------------
NAR      AC Restore                          No
NAT      AC Trouble                          No
NBA      Burglary alarm                      Yes
NBA1     Burglary alarm zone 1               No
...

sia> quit
🔌 Disconnecting...
👋 Goodbye!
```

#### Mode batch (ligne de commande)

```bash
# Envoyer "Close/Arm"
python3 tools/sia_client_cli.py 192.168.1.100 10015 6652 --send NCL

# Envoyer "Burglary alarm zone 1"
python3 tools/sia_client_cli.py 192.168.1.100 10015 6652 --send NBA:1

# Envoyer plusieurs événements
python3 tools/sia_client_cli.py 192.168.1.100 10015 6652 --send NCL NBA:1 NBA:2 NOP
```

#### Lister les codes

```bash
$ python3 tools/sia_client_cli.py --list

======================================================================
Available SIA Event Codes
======================================================================
Code     Description                         Zone Required
----------------------------------------------------------------------
NAR      AC Restore                          No
NAT      AC Trouble                          No
NBA      Burglary alarm                      Yes
NBA1     Burglary alarm zone 1               No
NBA2     Burglary alarm zone 2               No
NCG      Close Group                         Yes
NCL      Close/Arm                           No
NFA      Fire alarm                          Yes
NNR      Network Restore                     No
NNT      Network Trouble                     No
NOG      Open Group                          Yes
NOP      Open/Disarm                         No
NPA      Panic alarm                         No
NRP      Restore Path                        No
NRT      Test Restore                        No
NRX      Test                                No
NTR      Trouble Restore                     Yes
NTT      Trouble                             Yes
NXR      Transmitter Battery Restore         Yes
NXT      Transmitter Low Battery             Yes
======================================================================
```

### Options avancées

```bash
# Heartbeat personnalisé (défaut: 60s)
python3 tools/sia_client_cli.py 192.168.1.100 10015 6652 --heartbeat-interval 30

# ACK timeout personnalisé (défaut: 10s)
python3 tools/sia_client_cli.py 192.168.1.100 10015 6652 --ack-timeout 5.0

# Mode debug (logs détaillés)
python3 tools/sia_client_cli.py 192.168.1.100 10015 6652 --debug
```

### Codes SIA supportés

#### Alarmes
- **NBA** - Burglary alarm (nécessite zone)
- **NBA1** - Burglary alarm zone 1
- **NBA2** - Burglary alarm zone 2
- **NFA** - Fire alarm (nécessite zone)
- **NPA** - Panic alarm

#### Armement/Désarmement
- **NCL** - Close/Arm
- **NOP** - Open/Disarm
- **NCG** - Close Group (nécessite zone = numéro groupe)
- **NOG** - Open Group (nécessite zone = numéro groupe)

#### Problèmes/Restaurations
- **NAT** - AC Trouble
- **NAR** - AC Restore
- **NXT** - Transmitter Low Battery (nécessite zone)
- **NXR** - Transmitter Battery Restore (nécessite zone)
- **NNT** - Network Trouble
- **NNR** - Network Restore
- **NRP** - Restore Path
- **NTT** - Trouble (nécessite zone)
- **NTR** - Trouble Restore (nécessite zone)

#### Test
- **NRX** - Test
- **NRT** - Test Restore

---

## 🎯 Scénarios d'utilisation

### 1. Tester le serveur principal

```bash
# Terminal 1 - Serveur
python3 tools/sia_server.py 10015

# Terminal 2 - Client
python3 tools/sia_client_cli.py 127.0.0.1 10015 6652
sia> send NCL
```

### 2. Tester le failover primaire/backup

```bash
# Terminal 1 - Primaire (max 1 ACK)
python3 tools/sia_server.py 10017 --max-acks 1

# Terminal 2 - Backup (normal)
python3 tools/sia_server.py 10018

# Terminal 3 - Configurer Home Assistant avec :
#   Primary: 127.0.0.1:10017
#   Backup: 127.0.0.1:10018
#   fast_failover: true

# Observer la bascule après le premier message
```

### 3. Envoyer des événements en batch (automatisation)

```bash
# Script de test d'alarme
python3 tools/sia_client_cli.py 192.168.1.100 10015 6652 --send \
    NCL \      # Armer
    NBA:1 \    # Alarme zone 1
    NBA:2 \    # Alarme zone 2
    NOP        # Désarmer
```

### 4. Debug du protocole

```bash
# Client en mode debug
python3 tools/sia_client_cli.py 127.0.0.1 10015 6652 --debug

# Voir tous les messages SIA échangés (CRC, ACK, etc.)
```

---

## 📝 Notes

- Les outils utilisent `:memory:` pour buffer/sequence (pas de persistence)
- Le serveur accepte plusieurs clients simultanément
- Le client se déconnecte proprement avec Ctrl+C
- En mode interactif, tapez `quit` ou Ctrl+D pour quitter
- Les événements avec zone utilisent le format `CODE:ZONE` (ex: `NBA:1`)
- Le client attend toujours l'ACK avant de confirmer le succès

---

## 🐛 Dépannage

**Client ne se connecte pas**
- Vérifier que le serveur est démarré
- Vérifier host/port/firewall
- Utiliser `--debug` pour voir les détails

**ACK timeout**
- Le serveur est-il en mode `--max-acks` ?
- Vérifier les logs du serveur
- Augmenter `--ack-timeout` si réseau lent

**Zone incorrecte**
- Les zones doivent être entre 1 et 999
- Certains événements ne supportent pas les zones
- Utiliser `--list` pour voir quels codes nécessitent une zone

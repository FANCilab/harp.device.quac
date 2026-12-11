# Blanked inverso: sinusoide su AO0 spenta da DI0 basso

Lo script [blanked_sine.py](blanked_sine.py) fa suonare al QUAC una sinusoide a 20 Hz su **AO0** e usa **DI0** come ingresso di blanking.
Con `INVERT_BLANK = True` (il valore di default nello script) il blanking è **inverso**:

| DI0   | AO0                          |
|-------|------------------------------|
| HIGH  | segue la sinusoide           |
| LOW   | forzata a 0 V (blanked)      |

Con `INVERT_BLANK = False` il comportamento si ribalta (blank con DI0 HIGH).

## 1. Cosa serve

- Una QUAC con firmware **3.0** o successivo, cioè con il registro `DIPortInvert` (indirizzo 36).
  Se il firmware è più vecchio, va prima riprogrammato (vedi [firmware/README.md](../../firmware/README.md)).
- Un PC Windows, Linux o macOS con la QUAC collegata via USB.
- Il segnale di blanking su DI0, ad esempio un'onda quadra 0–3.3 V.
- AO0 collegata all'oscilloscopio oppure al driver del LED.

## 2. Creare l'environment

Usa uno dei due metodi: con **uv**, consigliato, oppure con un **venv** classico.

### Metodo A: uv (consigliato)

Lo script dichiara le proprie dipendenze nell'intestazione (`# /// script`), quindi uv crea e gestisce da solo un environment isolato con Python 3.12 e il pacchetto `harp`.
Non serve attivare niente.

1. Installa uv (una volta sola). Su Windows, in PowerShell:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

   Su Linux/macOS:

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   Chiudi e riapri il terminale, poi controlla che funzioni con `uv --version`.

2. Vai nella cartella degli script. Lo script importa `device.py`, che sta nella stessa cartella, quindi va lanciato da lì:

   ```powershell
   cd software\python
   ```

3. Lancialo. La prima volta uv scarica Python 3.12 e le dipendenze, e ci mette qualche secondo in più:

   ```powershell
   uv run blanked_sine.py
   ```

### Metodo B: venv + pip

Serve Python **3.12 o più recente** già installato (`python --version`).

```powershell
cd software\python
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install harp
python blanked_sine.py
```

Su Linux/macOS l'attivazione è `source .venv/bin/activate`.
Se PowerShell blocca `Activate.ps1`, esegui una volta `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

Il pacchetto `harp` porta con sé anche `numpy`, `pyserial` e `pandas`, quindi non serve installare altro.

## 3. Impostare la porta e i parametri

Apri [blanked_sine.py](blanked_sine.py) e modifica il blocco `CUSTOM SETTINGS`:

| Parametro              | Default        | Significato |
|------------------------|----------------|-------------|
| `COM_PORT`             | `COM14` / `/dev/ttyACM0` | Porta seriale della QUAC |
| `FREQUENCY_HZ`         | `20`           | Frequenza della sinusoide |
| `AMPLITUDE_VOLTS`      | `2.0`          | Ampiezza di picco, misurata dal centro |
| `VERTICAL_SHIFT_VOLTS` | `2.0`          | Offset DC (vedi l'avvertenza più sotto) |
| `UPDATE_FREQUENCY_HZ`  | `100_000`      | Campioni al secondo del DAC |
| `DURATION_US`          | `0`            | 0 = suona finché non premi di nuovo Invio |
| `INVERT_BLANK`         | `True`         | `True` = blank con DI0 LOW (inverso) |

Per trovare la porta:

- **Windows**: Gestione dispositivi → *Porte (COM e LPT)*, oppure in PowerShell:

  ```powershell
  Get-CimInstance Win32_SerialPort | Select-Object DeviceID, Description
  ```

- **Linux**: `ls /dev/ttyACM*`. Se ricevi "permission denied", aggiungi il tuo utente al gruppo `dialout` con `sudo usermod -aG dialout $USER`, poi esci e rientra.

> **Avvertenza sull'offset.** Nei commenti dello script è annotato che con il firmware 1.0 `vertical_shift` veniva applicato **doppio** (2.5 dava +5 V).
> Prima di collegare il driver del LED, controlla sempre l'uscita reale sull'oscilloscopio.
> Nel dubbio, parti da `VERTICAL_SHIFT_VOLTS = 0`.

## 4. Cablaggio

```
generatore / sorgente blanking ──► DI0      (0–3.3 V, GND in comune)
QUAC AO0 ───────────────────────► oscilloscopio o driver LED
```

## 5. Uso

```powershell
uv run blanked_sine.py
```

All'avvio lo script:

1. ferma AO0 (`DacAbort`), perché la QUAC rifiuta le impostazioni di DI0 mentre AO0 sta suonando;
2. imposta DI0 in modalità `BLANKING` e assegna il blanking alla sola AO0;
3. scrive il bit di DI0 in `DIPortInvert` (1 = inverso) e lascia invariati i bit degli altri pin;
4. stampa lo stato, ad esempio:
   `PinModeDI0: BLANKING, assigned: AO0, blank when DI0 is LOW, DI0 now: HIGH`.

Comandi da tastiera:

- **Invio**: fa partire la sinusoide; premuto di nuovo, la ferma;
- **q + Invio**: esce, lasciando AO0 ferma.

### Da sapere

- `DIPortInvert` **rimane salvato sulla scheda** finché non viene riscritto.
  Dopo questo script, anche altri programmi (Bonsai incluso) troveranno DI0 invertito.
  Per tornare al blanking normale, rilancia lo script con `INVERT_BLANK = False`, oppure scrivi tu il bit 0 di `DIPortInvert` a 0.
- Lo script riscrive `SineSettings0` prima di ogni avvio: dopo un `DacAbort` il player non è riarmato, e uno start senza nuove impostazioni non produrrebbe nessuna uscita.
- Con DI0 scollegato o flottante lo stato non è definito. Con il blanking inverso, DI0 LOW vuol dire uscita a 0 V, quindi assicurati che la sorgente di blanking sia collegata e alta quando vuoi vedere la sinusoide.

## Problemi comuni

| Sintomo | Causa probabile |
|---------|-----------------|
| `could not open port 'COM14'` | Porta sbagliata, oppure già aperta da un altro programma (Bonsai, un altro script) |
| `ModuleNotFoundError: No module named 'device'` | Lo script non è stato lanciato da `software/python` |
| `ModuleNotFoundError: No module named 'harp'` | Il venv non è attivo (metodo B), oppure stai usando `python` invece di `uv run` |
| Errore di scrittura su `DIPortInvert` | Il firmware è più vecchio della 3.0 e va aggiornato |
| AO0 resta sempre a 0 V | DI0 è LOW o flottante: con `INVERT_BLANK = True` l'uscita viene spenta |

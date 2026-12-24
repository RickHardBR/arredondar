<img src="logo.png" alt="OrcaFillet" width="76" height="76" />

# OrcaFillet (`v0.4.0`) — Plugin para OrcaSlicer

Estúdio 3D interativo (estilo **Fusion 360**) para arredondar e chanfrar arestas de **primitivas** e **peças prontas** diretamente dentro do **OrcaSlicer 2.4+**.

> Página visual de apresentação e instalação (estilo Orca Cloud Plugin Hub): abra [docs/index.html](docs/index.html) no navegador.

## Principais Recursos

- **Primitivas 3D:** Cubo/Caixa (12 arestas + modo Face), Cilindro, Disco, Cone/Tronco, Tubo (Oco, 4 bordas independentes), Prisma (N-lados) e Pirâmide/Tronco.
- **Peças Prontas (3D):**
  - Lê a malha real direto da **mesa do OrcaSlicer** (`orca.host.model()`) ou de qualquer arquivo **`.stl`** (binário ou ASCII).
  - Detecta arestas vivas automaticamente e agrupa em **Cadeias (*Edge Loops*)**.
  - Aplica **Fillet (Suave / Taubin)** ou **Chanfro** com prévia 3D em tempo real.
- **Presets rápidos:** *Suave 2 mm*, *Chanfro 1.5*, *Total 3 mm*, *Só topo 2.5*.
- **Hook opcional de fatiamento (`orca.slicing`)** e **preferências salvas (`prefs.json`)**.
- **100% offline** e **sem dependências externas**.

## Instalação Local Oficial

1. Abra o **OrcaSlicer** → **Arquivo → Plugins → Instalar plugin local**.
2. Selecione **`dist/orca_fillet-0.4.0-py3-none-any.whl`** ou **`orca_fillet_plugin.py`**.
3. Ative **OrcaFillet** e abra a aba **Arredondar**.

## Testes e Empacotamento

```powershell
python -m unittest discover -s tests -v
python build_wheel.py
```

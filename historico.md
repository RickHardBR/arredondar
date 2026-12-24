# Histórico de Alterações

## 2026-12-24 — Logo no topo do README.md (`1.0.0`)

### Resumo
- Adicionada `logo.png` no início do `README.md` com `width="76" height="76"` (equivalente a `20 × 20 mm` em 96 DPI, formato compatível com o GitHub).

### Principais arquivos alterados
- `README.md`
- `historico.md`

### Status do git
- Commit enviado para `origin/main` (`https://github.com/RickHardBR/arredondar.git`).

## 2026-12-24 — Lançamento OrcaFillet v1.0.0 e nova logo oficial transparente (`1.0.0`)

### Resumo
- **Versão promovida para `1.0.0`:** atualizado em `orca_fillet_plugin.py` (PEP 723 e cabeçalho da interface), `build_wheel.py`, `docs/index.html` e `tests/test_fillet_geometry.py`.
- **Nova logo oficial (`docs/logo.png` e `logo.png`):** processada a nova arte *OrcaFillet — Primitive Rounder Plugin* com fundo branco removido (alpha real `(0, 0, 0, 0)` nos 4 cantos, `833×833` em `docs/logo.png` e `512×512` em `logo.png`).
- **Limpeza de `dist/`:** gerado `dist/OrcaFillet-1.0.0-py3-none-any.whl` e removido o pacote `0.7.6`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `docs/index.html`
- `docs/logo.png`
- `logo.png`
- `tests/test_fillet_geometry.py`
- `dist/OrcaFillet-1.0.0-py3-none-any.whl`
- `historico.md`

### Status dos testes, build e git
- `python -m unittest discover -s tests -v`: **27 testes executados, 27 OK** (`0.696s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-1.0.0-py3-none-any.whl`).

## 2026-12-24 — Nome "OrcaFillet" exibido ao lado do ícone na barra (`0.7.6`)

### Resumo
- `FilletPage.get_name()` atualizado de `""` para **`"OrcaFillet"`**, exibindo o nome oficial ao lado do ícone `tab_icon.svg` na barra superior do OrcaSlicer.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status do build e git
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl`).

## 2026-12-24 — Ícone da barra com badge colorido de alto contraste (`0.7.6`)

### Resumo
- **`tab_icon.svg` atualizado:** adicionado fundo em badge quadrado arredondado (`23×23`, `rx="5.5"`, gradiente `#14b8a6 → #0f766e`) preenchendo todo o espaço do slot, cubo branco com contorno forte (`1.9px`) e arco/setas laranja (`#f97316`/`#fb923c`), garantindo o mesmo tamanho visual e destaque do ícone do *Name Sign*.

### Principais arquivos alterados
- `tab_icon.svg`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status do build e git
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl`).

## 2026-12-24 — Primitivas abrem 100% retas e modo Face funciona em Cilindro/outras formas (`0.7.6`)

### Resumo
- **Sem arredondamento automático ao abrir:** removido o bloco em `updatePrimitiveFields()` que preenchia `edgeConfig` automaticamente no topo (`3 mm` no cubo, `2.5 mm` nas demais formas). Além disso, clicar em uma nova peça em `Peças na mesa` agora zera `edgeConfig`, `selectedFace` e `selectedEdges`, garantindo que toda primitiva nova abra **100% reta**.
- **Modo `Face` em Cilindro, Disco, Cone, Tubo, Prisma e Pirâmide:** criado `primitiveFacesData()` generalizando a seleção/destaque azul + seta de arraste para dentro nas faces **topo** e **base** de todas as primitivas (antes só funcionava em `box`).

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status dos testes, build e git
- `python -m unittest discover -s tests -v`: **27 testes executados, 27 OK** (`0.701s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl`).

## 2026-12-24 — Ícone vetorial SVG nítido na barra do OrcaSlicer (`0.7.6`)

### Resumo
- **Novo `tab_icon.svg` (vetorial 24×24):** substitui o PNG rasterizado na barra superior do OrcaSlicer por um SVG nítido no estilo nativo do fatiador — cubo isométrico branco (`stroke #e5e7eb`) com aresta frontal arredondada e **arco/setas laranja sólidas (`#f97316`)**, legível mesmo em 18–20 px.
- `_tab_icon_path()` passa a priorizar `tab_icon.svg`, e `build_wheel.py` empacota `orcafillet/tab_icon.svg` no `.whl`.

### Principais arquivos alterados
- `tab_icon.svg`
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status do build e git
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl` inclui `orcafillet/tab_icon.svg`).

## 2026-12-24 — Ícone minimalista transparente na aba e remoção do texto "Arredondar" (`0.7.6`)

### Resumo
- **Novo ícone da barra do OrcaSlicer (`tab_icon.png`):** gerada versão minimalista com fundo transparente e recorte justo (zero sobra lateral/vertical, `256×256`), preenchendo o máximo possível do espaço da barra superior.
- **Logo do site e do Orca Cloud preservada:** `docs/logo.png` e `logo.png` continuam como a logo oficial do mascote *Orca Rounder*.
- **Aba sem texto:** `FilletPage.get_name()` alterado para `""` e `_tab_icon_path()` atualizado para priorizar `tab_icon.png`.
- **Empacotamento:** `build_wheel.py` agora inclui `orcafillet/tab_icon.png` no `.whl`.

### Principais arquivos alterados
- `tab_icon.png`
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status do build e git
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl` inclui `orcafillet/tab_icon.png`).

## 2026-12-24 — Ícone transparente na aba do OrcaSlicer e limpeza da página pública (`0.7.6`)

### Resumo
- **Página pública enxuta (`docs/index.html`):** removidas as abas internas **Publicar no Orca Cloud** e **Deploy GitHub / Vercel**, mantendo apenas **Visão Geral**, **Instalação Local** e **Como Usar**.
- **Ícone transparente na barra do OrcaSlicer (`get_icon`):** implementado `FilletPage.get_icon()` em `orca_fillet_plugin.py` retornando o caminho de `logo.png` (fundo transparente), e atualizado `build_wheel.py` para empacotar `logo.png` dentro do `.whl`.

### Principais arquivos alterados
- `docs/index.html`
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status dos testes, build e git
- `python -m unittest discover -s tests -v`: **27 testes executados, 27 OK** (`0.858s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl` inclui `orcafillet/logo.png`).

## 2026-12-24 — Nova logo PNG com fundo transparente e preparação para GitHub (`0.7.6`)

### Resumo
- **Logo oficial com fundo transparente:** processada a nova imagem enviada pelo usuário (mascote *Orca Rounder*) com remoção do fundo branco externo via flood-fill + suavização de borda, gerando `docs/logo.png` (`833×833`, alpha transparente) e `logo.png` (`512×512`). Removida a antiga `docs/logo.jpg`.
- **Página HTML atualizada (`docs/index.html`):** atualizada para referenciar `./logo.png`.
- **`.gitignore` criado:** ignora `__pycache__/`, `*.py[cod]`, `.plugin_state/`, logs, arquivos temporários, `.venv/`, `.vscode/`, `.idea/` e arquivos de sistema.
- **Publicação no GitHub:** repositório inicializado e preparado para envio em `https://github.com/RickHardBR/arredondar.git`.

### Principais arquivos alterados
- `docs/logo.png`
- `logo.png`
- `docs/index.html`
- `.gitignore`
- `historico.md`

### Status do git / push
- Commit `b9611e8` enviado com sucesso para `https://github.com/RickHardBR/arredondar.git` (`main`, 12 arquivos limpos).

## 2026-12-24 — Logo oficial, página HTML v0.7.6 para GitHub/Vercel e guia de publicação (`0.7.6`)

### Resumo
- **Logo oficial (`docs/logo.jpg`):** gerada em 1:1 (405 KB, dentro do limite de 2 MB do Orca Cloud), mostrando um cubo isométrico branco/prata com aresta arredondada e destaque ciano/âmbar sobre gradiente verde-petróleo.
- **Página HTML atualizada (`docs/index.html`):** atualizada para **`v0.7.6`**, usando `./logo.jpg`, pronta para deploy estático no **GitHub Pages** ou **Vercel** (pasta raiz `docs`), com 5 abas (**Visão Geral**, **Instalação Local**, **Como Usar**, **Publicar no Orca Cloud** e **Deploy GitHub / Vercel**) e links ativos para downloads e para o **Orca Cloud Plugin Hub**.
- **Teste atualizado:** `test_plugin_landing_page_exists` em `tests/test_fillet_geometry.py` agora valida `0.7.6`.

### Principais arquivos alterados
- `docs/logo.jpg`
- `docs/index.html`
- `tests/test_fillet_geometry.py`
- `historico.md`

### Status dos testes
- `python -m unittest discover -s tests -v`: **27 testes executados, 27 OK** (`0.740s`, Python 3.12.6).

## 2026-12-24 — Seta da face para dentro e limpeza automática da seleção após aplicar (`0.7.6`)

### Resumo
- **Seta azul do modo `Face` (`orca_fillet_plugin.py`):** invertida para apontar **para dentro** (no sentido da peça/face selecionada), no mesmo padrão do Autodesk Fusion 360. O eixo de arraste acompanha automaticamente o novo sentido (arrastar para dentro aumenta o raio).
- **Limpar seleção após aplicar:** após clicar em **Aplicar** (tanto em `Primitiva` quanto em `Malha Real`), a seleção atual é limpa automaticamente (`selectedFace = null`, `selectedEdges.clear()`, `readySel.clear()`), **mantendo todas as modificações aplicadas**.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status do build
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl`).

## 2026-12-24 — Remoção do seletor `Primitiva | Malha Real` em `Peça na Mesa` (`0.7.6`)

### Resumo
- Removidos os botões superiores **`Primitiva` | `Malha Real`** do painel esquerdo em ambas as vistas internas de **`Peça na Mesa`**.
- Adicionado o campo **`Arquivo .stl`** + **`Carregar STL no 3D`** diretamente no painel esquerdo de **`Peça na Mesa`**.
- Unificada a lista de peças da mesa (`renderReadyPlateObjects` espelhando `#objList`) com os botões rápidos **`Malha real 3D`** e **`Primitiva`** dentro do próprio card da peça, mantendo todas as funções (`Face (4)`, seta azul, `manifold3d`, `Cadeia (Loop)`, `Selecionar todas`, `Atrás: Não/Sim`, recuo fino por aresta) intactas.
- Mantida a correção de visibilidade das arestas selecionadas (`isSel` sempre visível em ciano mesmo com `Linhas: Hover`).

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **27 testes executados, 27 OK** (`0.927s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl`).

## 2026-12-24 — Correção da visibilidade das arestas selecionadas (`0.7.6`)

### Resumo
- **`drawScene` (`orca_fillet_plugin.py`):** corrigido o bug em que `isSel` dependia de `showAllPrimLines` (`Linhas: Hover`). Agora **arestas selecionadas** (via clique ou botões `Todas`, `Topo`, `Base`, `Verticais`) sempre aparecem em ciano (`#00f5d4`, espessura `3.2px`), mesmo com `Linhas: Hover` ativo. As demais linhas não selecionadas continuam ocultas até passar o mouse.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status do build
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl`).

## 2026-12-24 — Unificação das abas em "Peça na Mesa" (`0.7.6`)

### Resumo
- **Topo simplificado:** botão **`Primitivas 3D`** renomeado para **`Peça na Mesa`** e botão **`Peças Prontas (3D)`** removido da barra superior (ficam 3 abas: **Peça na Mesa**, **Álbum STLs**, **Fatiamento**).
- **Motor real 100% preservado:** dentro de **`Peça na Mesa`**, adicionado seletor compacto **`Primitiva` | `Malha Real`** no topo do painel esquerdo para alternar entre primitivas paramétricas (`Face (4)` + seta azul) e malha real `manifold3d` (`Cadeia (Loop)`, `Selecionar todas`, `Atrás: Não/Sim`, recuo fino por aresta e `.stl`) **sem trocar de aba**.
- **Correção do clique no card da mesa:** clicar em um objeto (ex.: `Cubo`) em **Peças na mesa** agora carrega a primitiva na própria tela em vez de redirecionar automaticamente. O botão **`Malha real 3D`** continua abrindo o modo de malha real `manifold3d` dentro da mesma aba **`Peça na Mesa`**.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **27 testes executados, 27 OK** (`0.955s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl`).

## 2026-12-24 — Padrão visual unificado em Peças Prontas (3D) (`0.7.6`)

### Resumo
- Replicado na aba **`Peças Prontas (3D)`** o mesmo padrão visual da aba **`Primitivas 3D`**, sem alterar nenhuma lógica do motor booleano `manifold3d`, recuos ou cortes acumulados:
  - Barra de ferramentas vertical à esquerda com ícones SVG e botão **`« Recolher`** / **`»`** (`Aresta`, `Cadeia (Loop)`, `Selecionar todas`, `Limpar seleção`, `Limpar modificações` com confirmação, `Desfazer`, `Atrás: Não/Sim`).
  - **`Reset câmera`** mantido no canto superior direito com ícone de câmera.
  - Painéis laterais recolhíveis com **`«`** / **`»`** (**Carregar peça pronta** e **Acabamento da peça pronta**).

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **27 testes executados, 27 OK** (`0.899s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl`).

## 2026-12-24 — Projeção não-sequencial nos cantos de 2 arestas (esquadria 45°) (`0.7.6`)

### Resumo
- **`_project_box_vertex` (`fillet_geometry.py` e `orca_fillet_plugin.py`):** a etapa 2 (projeção 2D das arestas que não formam canto esférico de 3 arestas) agora lê sempre as distâncias originais (`d_orig`) e acumula o maior deslocamento por face (`req_delta`), em vez de sobrescrever `d` sequencialmente. Isso elimina a dupla deformação ("amassado") nos 4 cantos quando uma face inteira é arredondada no modo **Face**, produzindo um encontro simétrico em esquadria (45°).

### Principais arquivos alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **27 testes executados, 27 OK** (`0.856s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl`).

## 2026-12-24 — Ajuste do botão Limpar campos (`0.7.6`)

### Resumo
- **`Limpar campos` (`Primitivas 3D`):** agora limpa apenas os números dentro dos campos de medidas (`X`, `Y`, `Z` e extras), sem limpar o nome e sem apagar a peça, seleção ou modificações da tela.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl`).

## 2026-12-24 — Melhorias de layout e menus recolhíveis em Primitivas 3D (`0.7.6`)

### Resumo
- **Barra de ferramentas vertical no viewport (`Primitivas 3D`):** os botões (`Aresta`, `Face (4)`, `Todas`, `Topo`, `Base`, `Verticais`, `Limpar seleção`, `Limpar modificações`, `Desfazer`, `Linhas: Hover`) agora ficam organizados **na vertical** à esquerda com ícones vetoriais inline (SVG) e botão **Recolher (`«`/`»`)** para minimizar e exibir apenas os ícones (mantendo tooltips).
- **Botões de limpeza separados:**
  - `Limpar` renomeado para **`Limpar seleção`** (limpa apenas a seleção atual sem remover modificações).
  - Novo botão **`Limpar modificações`** com aviso de confirmação (`confirm`) informando que todas as modificações serão apagadas e o item voltará ao estado original.
- **`Reset câmera`:** mantido na mesma posição (canto superior direito do viewport), agora com ícone de câmera.
- **Card `Peça` (medidas):** adicionado botão **`Limpar campos`** para esvaziar nome e dimensões.
- **Painéis laterais recolhíveis (`«` / `»`):**
  - Painel esquerdo (**Peças na mesa**): botão `«` para ocultar e botão flutuante `»` para exibir novamente.
  - Painel direito (**Peça / medidas / modificações**): botão `»` para ocultar e botão flutuante `«` para exibir novamente.
- Versão mantida como **`0.7.6`**, conforme solicitado.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **27 testes executados, 27 OK** (`0.825s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl`).

## 2026-12-24 — Correção do botão Limpar em Face e dos "pezinhos" nos cantos (`0.7.6`)

### Resumo
- **Botão `Limpar` no modo `Face` (`Primitivas 3D`):** `btnClearRules` e `applySelectionPreset` agora também limpam `selectedFace = null`, removendo o destaque azul e a seta de arraste.
- **Fim dos "pezinhos" nos cantos com raios diferentes (`generate_rounded_box`):** quando uma face é arrastada com a seta para um raio muito maior que o das arestas adjacentes, `active_corners` agora só aplica trava esférica de 3 arestas quando os raios do canto são compatíveis (`max(rs) - min(rs) <= 0.15`). Isso evita que os cantos fiquem travados numa esfera pequena e gerem 4 pontas salientes.
- **Teste de regressão:** adicionado `test_mismatched_face_radii_have_no_corner_protrusions` em `tests/test_fillet_geometry.py`.
- Limpeza de `dist/`: mantido apenas `dist/OrcaFillet-0.7.6-py3-none-any.whl`.
- **Nenhuma alteração** em **Peças Prontas (3D)**, motor booleano `manifold3d`, **Álbum STLs**, **Fatiamento** ou envio para a mesa.

### Principais arquivos alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `tests/test_fillet_geometry.py`
- `dist/OrcaFillet-0.7.6-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **27 testes executados, 27 OK** (`0.896s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.6-py3-none-any.whl`).

## 2026-12-24 — Cards uniformes no Álbum STLs e seta de arraste em Face (`0.7.5`)

### Resumo
- **Cards de altura idêntica no `Álbum STLs`:** `.album-card` agora tem altura fixa (`214px`), miniatura fixa no topo (`128px`), `.album-name` limitado a 2 linhas com reticências (`-webkit-line-clamp: 2`) e tooltip `title` com o nome completo, e `.album-meta` alinhado na base (`margin-top: auto`).
- **Seleção de face azul + seta interativa estilo Fusion 360 (`Primitivas 3D` → modo `Face`):**
  - Clicar em uma face do Cubo/Caixa destaca a face inteira em azul translúcido e desenha uma seta apontando para fora com etiqueta flutuante **`X.XX mm`**.
  - Arrastar a seta ajusta o raio/chanfro em tempo real e aplica automaticamente nas 4 arestas da face selecionada.
- **Nenhuma alteração** em **Peças Prontas (3D)**, motor booleano `manifold3d`, corte parcial, recuos por aresta, `Ctrl+Z`, pan da câmera ou envio para a mesa.
- Limpeza de `dist/`: mantido apenas `dist/OrcaFillet-0.7.5-py3-none-any.whl`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.7.5-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **26 testes executados, 26 OK** (`0.874s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.5-py3-none-any.whl`).

## 2026-12-24 — Correção da escala real da mesa (`78.18 mm`) e permissões em pasta (`0.7.4`)

### Resumo
- **Escala real preservada (`extract_plate_object_tris`):** corrigido o bug em que um Cubo redimensionado na mesa (ex.: `78.18 × 78.18 × 78.18 mm`) voltava com o tamanho bruto interno (`25 × 25 × 25 mm`). Agora o plugin compara o `bounding_box` real do objeto com o da malha bruta e aplica a escala exata `(wx/rx, wy/ry, wz/rz)` centrada.
- **Permissões agrupadas (`orca.request_permissions`):** atualizado para solicitar `fs_read` e `fs_readwrite` cobrindo a pasta de saída (`Downloads\orca_arredondados`, com barra final e `\*`) e a pasta de preferências (`_storage_dir()`), além do executável do OrcaSlicer (`process`), com fallback seguro caso a build não aceite algum parâmetro.
- Limpeza de `dist/`: mantido apenas `dist/OrcaFillet-0.7.4-py3-none-any.whl`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.7.4-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **26 testes executados, 26 OK** (`1.362s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.4-py3-none-any.whl`).

## 2026-12-24 — Declaração mínima de permissões na ativação (`0.7.3`)

### Resumo
- Adicionada chamada única **`orca.request_permissions(...)`** dentro de `OrcaFilletPlugin.register_capabilities()` solicitando apenas o mínimo necessário:
  - **`fs_readwrite`**: somente a pasta de saída dos STLs (`output_dir` / `Downloads/orca_arredondados`).
  - **`process`**: somente o executável do próprio OrcaSlicer (para **Enviar para a mesa**).
  - Zero acesso à rede.
- Envolvido com `hasattr` e `try/except` para compatibilidade segura entre versões.
- Nenhuma outra parte do plugin foi alterada.
- Limpeza de `dist/`: mantido apenas `dist/OrcaFillet-0.7.3-py3-none-any.whl`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.7.3-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **26 testes executados, 26 OK** (`1.850s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.3-py3-none-any.whl`).

## 2026-12-24 — Ajuste de altura dos cards no Álbum STLs (`0.7.2`)

### Resumo
- Adicionados `align-content: start; align-items: start;` em `.album-grid` para impedir que os cards de miniatura no **Álbum STLs** se estiquem pela altura inteira da janela.
- Nenhuma outra parte do plugin foi alterada.
- Gerado `dist/OrcaFillet-0.7.2-py3-none-any.whl`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.7.2-py3-none-any.whl`
- `historico.md`

### Status do build
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.2-py3-none-any.whl`).

## 2026-12-24 — Envio direto para a mesa via Single Instance (`0.7.1`)

### Resumo
- Atualizada exclusivamente a função `_try_send_files_to_plate` (mais helper `_find_orcaslicer_exe`) para adotar o fluxo oficial do **OrcaSlicer 2.5+** (usado por *Initial Name Sign* / *STLViewer*):
  1. Mantém tentativa de API nativa futura em `orca.host.plater()` / `orca.host.ui`.
  2. Localiza o executável do OrcaSlicer e dispara `subprocess.Popen([orca_exe, *valid_paths])` para encaminhar o(s) STL(s) direto para a instância aberta (Single Instance) sem limpar a mesa.
  3. Fallback no Windows via `os.startfile` caso o executável não seja encontrado.
- Mantido tudo que já funcionava intacto.
- Limpeza de `dist/`: mantido apenas `dist/OrcaFillet-0.7.1-py3-none-any.whl`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.7.1-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **26 testes executados, 26 OK** (`3.239s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.1-py3-none-any.whl`).

## 2026-12-24 — Álbum de STLs com miniaturas 3D e envio para a mesa (`0.7.0`)

### Resumo
- **Nomes únicos sem sobrescrita (`_unique_stl_path`):** STLs gerados recebem sufixo automático (`_2.stl`, `_3.stl`, ...) quando já existe arquivo com o mesmo nome na pasta de saída.
- **Cópia automática + botão `Enviar para a mesa` (`_try_send_files_to_plate`):**
  - Ao gerar o STL em **Primitivas 3D** ou **Peças Prontas (3D)**, o caminho é copiado automaticamente para a área de transferência.
  - Adicionado botão **Enviar para a mesa**, que verifica os métodos disponíveis em `orca.host.plater()`, `orca.host.ui` e `orca.host` (exibindo diagnóstico dos atributos caso a versão instalada do OrcaSlicer não exponha método público de importação direta).
- **Nova aba `Álbum STLs`:**
  - Lista todos os `.stl` da pasta de saída com **miniatura 3D offline** (`<canvas>`), contagem de triângulos, tamanho e data.
  - Checkbox em cada card com ações em lote: **Marcar todos**, **Desmarcar**, **Enviar para a mesa**, **Deletar selecionados** (com confirmação), **Atualizar álbum** e **Abrir pasta**.
- **Regra de segurança mantida:** zero alterações em `_project_box_vertex`, motor booleano `manifold3d`, corte parcial, recuos por aresta, `Ctrl+Z`, pan da câmera ou linhas no hover.
- Adicionado teste `test_album_unique_paths_list_and_delete` cobrindo caminhos únicos, listagem com miniatura, deleção e envio para a mesa.
- Limpeza de `dist/`: mantido apenas `dist/OrcaFillet-0.7.0-py3-none-any.whl`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.7.0-py3-none-any.whl`
- `tests/test_fillet_geometry.py`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **26 testes executados, 26 OK** (`2.318s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.7.0-py3-none-any.whl`).

## 2026-12-24 — Cantos esféricos 3D suaves, linhas só no hover e limpeza de wheels antigos (`0.6.3`)

### Resumo
- **Correção cirúrgica em `_project_box_vertex`:** cantos onde 3 arestas de *fillet* se encontram (ex.: topo + verticais) agora são resolvidos **primeiro em passe único exato** (octante de esfera), ignorando as 3 projeções 2D subsequentes nesse canto — eliminando a dupla deformação/vinco nos cantos.
- **Visual limpo em `Primitivas 3D`:** arestas fixas ficam ocultas por padrão e aparecem apenas ao passar o mouse (*hover*), com botão **`Linhas: Hover / Sempre`** na barra do viewport.
- **Limpeza de `dist/`:** removidos todos os arquivos `.whl` antigos, mantendo apenas `dist/OrcaFillet-0.6.3-py3-none-any.whl`.
- Adicionado teste `test_top_plus_vertical_fillet_creates_smooth_spherical_corners` validando `0` arestas abertas e distância radial ≤ `r` no octante de esfera.
- Nenhuma alteração em **Peças Prontas (3D)**, motor booleano `manifold3d`, corte parcial, recuos por aresta, `Ctrl+Z` ou pan da câmera.

### Principais arquivos alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.6.3-py3-none-any.whl`
- `tests/test_fillet_geometry.py`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **25 testes executados, 25 OK** (`2.088s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.6.3-py3-none-any.whl`).

## 2026-12-23 — Recuo Início / Fim independente por aresta (`0.6.2`)

### Resumo
- **Recuo por aresta (`readyTrims` + `edge_trims`):** antes os valores de **Recuo Início** e **Recuo Fim** eram globais e afetavam todas as arestas selecionadas. Agora cada aresta guarda seu próprio `{ start, end }`:
  - Clicar em uma nova aresta carrega o recuo **dela** (ou `0 / 0`).
  - Ajustar **Recuo Início / Fim** (ou botões `−` / `+`) altera apenas a última aresta selecionada (`readyActiveEdgeId`).
  - O viewport 3D desenha o tracejado laranja individual de cada aresta e o backend booleano (`boolean_round_mesh_edges` / `_run_ready_ops`) aplica `edge_trims` por aresta.
- Gerado `dist/OrcaFillet-0.6.2-py3-none-any.whl`.

### Principais arquivos alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.6.2-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **24 testes executados, 24 OK** (`1.576s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.6.2-py3-none-any.whl`).

## 2026-12-23 — Meia-esquadria automática (*miter*) e pan da câmera com botão do meio (`0.6.1`)

### Resumo
- **União fluida entre arestas selecionadas (`_compute_miter_extensions`):** quando 2 ou mais arestas selecionadas compartilham um vértice, apenas a ponta compartilhada recebe extensão automática de meia-esquadria (`r * tan(turn/2) + 0.08`, usando `extend_start` / `extend_end` independentes), eliminando as pontas triangulares nos encontros sem invadir pontas livres.
- **Pan da câmera com clique do scroll (`button === 1`):** adicionado deslocamento horizontal/vertical da câmera (`camPanX/Y` e `rPanX/Y`) nas abas **Primitivas 3D** e **Peças Prontas (3D)**, com reset automático ao clicar em **Reset câmera** ou dar duplo clique.
- Gerado `dist/OrcaFillet-0.6.1-py3-none-any.whl`.

### Principais arquivos alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.6.1-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **24 testes executados, 24 OK** (`2.115s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.6.1-py3-none-any.whl`).

## 2026-12-23 — Cortes acumulados (estilo Fusion 360) e seleção com `Shift+clique` (`0.6.0`)

### Resumo
- **Operações acumuladas em peças prontas (`_run_ready_ops` + `readyOps`):**
  - Ao aplicar um novo arredondamento/chanfro, os cortes anteriores **não são mais perdidos** — cada clique em **Aplicar na peça (acumular)** adiciona o corte à lista **Cortes aplicados** (com seus próprios raio, estilo, segmentos e recuos início/fim) e reconstrói o sólido booleano a partir da malha base.
  - Cada item da lista tem botão **`×`** para remover apenas aquele corte, além de **`Limpar`** e **`↶ Desfazer` / `Ctrl+Z`**.
  - **Gerar STL arredondado** exporta todas as operações acumuladas.
- **Seleção única + `Shift+clique`:** nas duas abas (**Primitivas 3D** e **Peças Prontas (3D)**), clique simples seleciona apenas 1 aresta/cadeia; **`Shift+clique`** adiciona ou remove múltiplas arestas.
- Gerado `dist/OrcaFillet-0.6.0-py3-none-any.whl`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.6.0-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **24 testes executados, 24 OK** (`1.455s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.6.0-py3-none-any.whl`).

## 2026-12-23 — Seletor de passo de ajuste fino e botões `−`/`+` (`0.5.5`)

### Resumo
- Adicionada barra de seleção **Passo do ajuste fino (mm)** com opções **`0.05`**, **`0.1`** (padrão), **`0.2`**, **`0.4`**, **`0.5`** e **`1.0`** na aba **Peças Prontas (3D)**.
- O passo escolhido atualiza automaticamente o `step` de **Recuo Início**, **Recuo Fim** e **Raio / Dist. (mm)**.
- Adicionados botões rápidos **`−` / `+`** ao lado de **Recuo Início** e **Recuo Fim** para ajuste preciso com 1 clique.
- Gerado `dist/OrcaFillet-0.5.5-py3-none-any.whl`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.5.5-py3-none-any.whl`
- `historico.md`

### Status do build
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.5.5-py3-none-any.whl`).

## 2026-12-23 — Desfazer (`Ctrl+Z`), ocultação de arestas de trás e limpeza de rebarbas (`0.5.4`)

### Resumo
- **Botão `↶ Desfazer` + atalho `Ctrl+Z`:** adicionado histórico de desfazer nas abas **Primitivas 3D** (`primUndoStack`) e **Peças Prontas (3D)** (`readyUndoStack`), com atalho global `Ctrl+Z` / `Cmd+Z`.
- **Arestas ocultas de trás escondidas por padrão:** adicionada filtragem por normal em relação à câmera (`isNormalFacingCamera`), reduzindo a opacidade das arestas frontais não selecionadas (`rgba(255,255,255,0.16)`) e adicionado o botão **`Atrás: Não / Sim`** para alternar o modo raio-X.
- **Limpeza de pontas/rebarbas finas na base:** padrão de `extend_ends` ajustado para **`+0.12 mm`** em pontas **sem recuo manual** (`trim == 0`), enquanto pontas com **Recuo Início/Fim** (`trim > 0`) continuam parando exatamente no marcador.
- Gerado `dist/OrcaFillet-0.5.4-py3-none-any.whl`.

### Principais arquivos alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.5.4-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **24 testes executados, 24 OK** (`1.136s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.5.4-py3-none-any.whl`).

## 2026-12-23 — Corte parcial (Recuo Início / Fim) com marcadores 3D (`0.5.3`)

### Resumo
- Adicionados os parâmetros **`trim_start`** e **`trim_end`** em `build_edge_cutter_tris` e `boolean_round_mesh_edges` para permitir parar o corte booleano antes de junções em T onde a aresta do STL continua para dentro de outra parede.
- Na aba **Peças Prontas (3D)**, adicionados os campos **Recuo Início (● mm)** e **Recuo Fim (● mm)** com visualização em tempo real no viewport:
  - Ponto **âmbar (●)** marca o início e **verde (●)** marca o fim.
  - Trecho ignorado aparece tracejado em laranja; trecho ativo permanece em ciano.
- Adicionada asserção de corte parcial em `test_edge_cutter_solid_is_watertight_and_positive_volume` (aresta de `40 mm` com `trim_start=10` e `trim_end=10` gera cortador *watertight* de exatamente `20 mm`).
- Gerado `dist/OrcaFillet-0.5.3-py3-none-any.whl`.

### Principais arquivos alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.5.3-py3-none-any.whl`
- `tests/test_fillet_geometry.py`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **24 testes executados, 24 OK** (`0.957s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.5.3-py3-none-any.whl`).

## 2026-12-23 — Correção dos vincos em junções em T (`0.5.2`)

### Resumo
- Alterado o padrão de `extend_ends` em `build_edge_cutter_tris` / `boolean_round_mesh_edges` de `0.08` para **`0.0` mm**, evitando que o cortador booleano invada paredes perpendiculares nos encontros de duas arestas.
- Adicionado seletor **Acabamento nas pontas** na aba **Peças Prontas (3D)**: *Parar no vértice (0 mm — evita vincos)*, *Recuar leve (-0.15 mm — paredes inclinadas)* ou *Estender leve (+0.08 mm — arestas livres)*.
- Proteção adicionada para impedir inversão quando `extend_ends` negativo é maior que metade do comprimento da aresta.
- Gerado `dist/OrcaFillet-0.5.2-py3-none-any.whl`.

### Principais arquivos alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.5.2-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **24 testes executados, 24 OK** (`1.837s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.5.2-py3-none-any.whl`).

## 2026-12-23 — Botão "Copiar endereço" do STL gerado (`0.5.1`)

### Resumo
- Adicionado botão **Copiar endereço** logo abaixo do caminho do arquivo `.stl` gerado nas abas **Primitivas 3D** e **Peças Prontas (3D)**.
- Implementada cópia com `navigator.clipboard.writeText` + fallback `document.execCommand('copy')` (para WebViews restritas) e feedback visual **`Copiado!`**.
- Gerado `dist/OrcaFillet-0.5.1-py3-none-any.whl`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.5.1-py3-none-any.whl`
- `historico.md`

### Status do build
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.5.1-py3-none-any.whl`).

## 2026-12-23 — Motor booleano exato com `manifold3d` (`0.5.0`)

### Resumo
- Substituído o método de empurrar vértices/subdivisão parcial (que causava frestas e deformava triângulos longos próximos a furos) por **operação booleana exata via `manifold3d`** (`boolean_round_mesh_edges`):
  - Criado `build_edge_cutter_tris` gerando sólidos cortadores fechados (*watertight*, volume positivo) ao longo de qualquer aresta convexa com perfil **Fillet** (arco circular exato tangente às duas faces) ou **Chanfro** (cunha reta exata).
  - Subtração booleana em lote (`batch_boolean` + `solid - cutter_union`), mantendo furos e faces planas 100% intactos e sem *T-junctions*.
- Adicionado `"manifold3d"` em `dependencies` no cabeçalho PEP 723 (`orca_fillet_plugin.py`) e `Requires-Dist: manifold3d` em `build_wheel.py`.
- Campo da aba **Peças Prontas (3D)** atualizado de `Passes (Fillet)` para `Segmentos (Fillet)` (padrão `12`).
- Adicionado teste `test_edge_cutter_solid_is_watertight_and_positive_volume` validando `0` arestas abertas e volume positivo nos cortadores `fillet` e `chamfer`.
- Gerado `dist/OrcaFillet-0.5.0-py3-none-any.whl`.

### Principais arquivos alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.5.0-py3-none-any.whl`
- `tests/test_fillet_geometry.py`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **24 testes executados, 24 OK** (`3.210s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.5.0-py3-none-any.whl`).

## 2026-12-23 — Correção crítica de precisão em peças reais (`0.4.5`)

### Resumo
- Corrigida a divergência de arredondamento que impedia **qualquer** vértice de peças reais de ser modificado:
  - `detect_sharp_edges` truncava `p0`, `p1`, `n1`, `n2` para **3 casas decimais**, enquanto `round_mesh_edges` / `bevel_mesh_vertices` comparavam com **4 casas decimais**. Em malhas CAD/STL reais com coordenadas fracionárias, nenhuma aresta coincidia.
  - Agora as coordenadas das arestas vivas são preservadas com **6 casas decimais** e todas as funções usam `precision=3` (1 mícron) de forma consistente.
- Alinhada a implementação de `round_mesh_edges` (subdivisão local 1-para-4 + recuo na bissetriz) entre `fillet_geometry.py` e `orca_fillet_plugin.py`.
- Adicionado teste de regressão `test_high_precision_stl_vertices_match_detected_edges` com coordenadas de 6 casas decimais validando redução real de volume tanto em `chamfer` quanto em `fillet`.
- Gerado `dist/OrcaFillet-0.4.5-py3-none-any.whl`.

### Principais arquivos alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.4.5-py3-none-any.whl`
- `tests/test_fillet_geometry.py`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **23 testes executados, 23 OK** (`0.442s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.4.5-py3-none-any.whl`).

## 2026-12-23 — Prévia e fillet visível em peças prontas (`0.4.4`)

### Resumo
- Substituído o passo Taubin que cancelava o deslocamento em arestas longas de peças grandes por **subdivisão local 1-para-4 nas faces que tocam as arestas selecionadas** seguida de **recuo real na direção da bissetriz** (`round_mesh_edges`).
- Adicionado feedback imediato `"Calculando prévia 3D..."` ao clicar em **Atualizar prévia 3D** e corrigido o texto do aviso de malha grande (`30.000` triângulos).
- Gerado `dist/OrcaFillet-0.4.4-py3-none-any.whl`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.4.4-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **22 testes executados, 22 OK** (`0.640s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.4.4-py3-none-any.whl`).

## 2026-12-23 — Peças negativas filtradas, tela limpa e prévia aprimorada (`0.4.3`)

### Resumo
- **Filtro de volumes sólidos (`_is_model_part_volume`):** ao extrair peças da mesa do OrcaSlicer, agora ignora peças negativas (ex.: logo `ps5`), modificadores e bloqueadores/reforços de suporte.
- **Alinhamento de sub-volumes (`_apply_volume_matrix`):** aplica a matriz 4×4 local do volume (quando exposta) para manter partes da montagem nas posições originais.
- **Tela inicial limpa:** o viewport de **Primitivas 3D** não pré-carrega mais um retângulo antigo ao abrir — começa vazio até o usuário selecionar uma peça ou preset.
- **Prévia de peças prontas melhorada:** limite aumentado para `30.000` triângulos e `600` arestas vivas, distância padrão `2.0 mm` e mensagem de status informando quantas arestas foram modificadas.
- Gerado `dist/OrcaFillet-0.4.3-py3-none-any.whl`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.4.3-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **22 testes executados, 22 OK** (`0.807s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.4.3-py3-none-any.whl`).

## 2026-12-23 — Correção PEP 427 do pacote wheel (`0.4.2`)

### Resumo
- Corrigida a inconsistência entre o nome do arquivo `.whl`/`.dist-info` (`orca_fillet`), o pacote interno (`orcafillet`) e o `Name:` no `METADATA` (`OrcaFillet`), resolvendo `ModuleNotFoundError: No module named 'orcafillet'`.
- Agora `PKG_NAME = "orcafillet"` e `DIST_NAME = "OrcaFillet"` geram `dist/OrcaFillet-0.4.2-py3-none-any.whl` com `orcafillet/__init__.py`, `orcafillet/plugin.py` e `OrcaFillet-0.4.2.dist-info/METADATA` (`Name: OrcaFillet`).
- Adicionado `try/except ImportError` em `orca_fillet/__init__.py` dentro do wheel para inspeção segura fora do OrcaSlicer.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/OrcaFillet-0.4.2-py3-none-any.whl`
- `historico.md`

### Status dos testes e build
- Simulação de carregamento com mock de `orca`: **OK** (`OrcaFilletPlugin` carregado e capabilities registradas).
- `python build_wheel.py`: **OK** (`dist/OrcaFillet-0.4.2-py3-none-any.whl`).

## 2026-12-23 — Correção da leitura de malhas da mesa (`0.4.1`): `numpy` e UX de abertura 3D

### Resumo
- Corrigido o erro `numpy is required to access geometry/mesh arrays; add dependencies = ["numpy"] to your plugin metadata`:
  - Adicionado `dependencies = ["numpy"]` no cabeçalho PEP 723 de `orca_fillet_plugin.py` e `Requires-Dist: numpy` em `build_wheel.py`.
- Melhorado o extrator de malhas `_read_mesh_tris_any` para suportar `its.vertices`/`indices`, `facets`/`faces`/`triangles`, conversão automática via `.tolist()` para arrays NumPy e diagnóstico de atributos se algum formato variar.
- Melhorada a UX na lista **Peças na mesa** da aba **Primitivas 3D**: botão direto **Malha real 3D** que troca automaticamente para **Peças Prontas (3D)** e carrega a peça selecionada.
- Cabeçalho de abas ajustado (`flex-shrink: 0`) para nunca ficar oculto em janelas mais estreitas.
- Corrigido `Name:` no `METADATA` do wheel (`build_wheel.py`) de `orca_fillet` para `OrcaFillet` para exibição profissional na lista de Plugins do OrcaSlicer.
- Versão atualizada para `0.4.1` e gerado `dist/orca_fillet-0.4.1-py3-none-any.whl`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `build_wheel.py`
- `dist/orca_fillet-0.4.1-py3-none-any.whl`
- `tests/test_fillet_geometry.py`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **22 testes executados, 22 OK** (`0.997s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/orca_fillet-0.4.1-py3-none-any.whl`).

## 2026-12-23 — OrcaFillet (`0.4.0`): Editor 3D de Peças Prontas + Página de Plugin

### Resumo
- **Identidade oficial definida:** nome **OrcaFillet** (`orca_fillet`), com pacote wheel `dist/orca_fillet-0.4.0-py3-none-any.whl`.
- **Editor 3D completo para Peças Prontas (`Peças Prontas (3D)`):**
  - Extração de malha real direto da mesa do OrcaSlicer (`extract_plate_object_tris` via `orca.host.model()`), mantendo também carregamento de `.stl` (binário ou ASCII).
  - Detecção de arestas vivas + agrupamento em **cadeias contínuas / Edge Loops** (`group_edge_loops` via union-find) com modo de seleção **Aresta** ou **Cadeia (Loop)**.
  - Motor `round_mesh_edges` suportando **Chanfro** e **Fillet suave (Taubin)** restrito aos vértices selecionados.
  - Viewport 3D interativo dedicado com prévia ao vivo (`preview_ready_mesh`), exportação (`apply_ready_mesh`) e proteção para malhas grandes (`> 12.000` triângulos na prévia).
- **Página visual de plugin (`docs/index.html`):** criada no estilo Orca Cloud Plugin Hub com `icon.svg`, badges, botões de download (`.whl` / `.py`) e abas (*Visão Geral*, *Instalação Local*, *Como Usar*, *Publicar no Orca Cloud*).
- Atualizados `build_wheel.py`, `README.md` e `tests/test_fillet_geometry.py`.

### Principais arquivos criados/alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `docs/index.html`
- `build_wheel.py`
- `dist/orca_fillet-0.4.0-py3-none-any.whl`
- `tests/test_fillet_geometry.py`
- `README.md`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **22 testes executados, 22 OK** (`0.744s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/orca_fillet-0.4.0-py3-none-any.whl`).

## 2026-12-23 — Suite completa (`0.3.0`): Face-click, Presets, Tubo/Prisma/Pirâmide, STL Genérico, Hook `orca.slicing`, Preferências e Wheel

### Resumo
- **Seleção por face + presets rápidos:** adicionado modo **Face (4)** no viewport 3D (clicar numa face do Cubo/Caixa seleciona suas 4 arestas) e presets *Suave 2 mm*, *Chanfro 1.5*, *Total 3 mm* e *Só topo 2.5*.
- **Novas primitivas fechadas (*watertight*):** **Tubo (Cilindro oco)** com 4 bordas independentes (`top_outer`, `top_inner`, `bottom_outer`, `bottom_inner`), **Prisma (N-lados: 3–32)** e **Pirâmide / Tronco**.
- **STL Genérico:** leitor de STL binário e ASCII (`read_stl_triangles`), detector de arestas vivas por ângulo diedral (`detect_sharp_edges`) e chanfro de vértices (`bevel_mesh_vertices`) com aba própria **STL Genérico**.
- **Hook opcional de fatiamento (`orca.slicing`):** adicionada capability `CornerRoundingSlicingHook` (segura se `orca.slicing` não estiver disponível) com aba **Fatiamento**.
- **Preferências salvas (`prefs.json`):** persistência de `output_dir`, `segments`, `slicing_enabled` e `slicing_radius`.
- **Acabamento e distribuição:** adicionados `icon.svg` e `build_wheel.py`, gerando `dist/orca_rounded_primitives-0.3.0-py3-none-any.whl`.
- Versão atualizada para `0.3.0` no cabeçalho PEP 723 de `orca_fillet_plugin.py`.

### Principais arquivos criados/alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `icon.svg`
- `build_wheel.py`
- `dist/orca_rounded_primitives-0.3.0-py3-none-any.whl`
- `tests/test_fillet_geometry.py`
- `README.md`
- `historico.md`

### Status dos testes e build
- `python -m unittest discover -s tests -v`: **20 testes executados, 20 OK** (`0.584s`, Python 3.12.6).
- `python build_wheel.py`: **OK** (`dist/orca_rounded_primitives-0.3.0-py3-none-any.whl`).

## 2026-12-23 — Correção do "bico" em 45° no fillet por aresta (`0.2.1`)

### Resumo
- Corrigida a causa do "bico" / faceta pontuda nos cantos arredondados da caixa (`_project_box_vertex`):
  - A distância da face oposta agora é atualizada junto quando uma face é deslocada para dentro (antes a média final cortava o arredondamento pela metade).
  - Substituída a projeção iterativa por **mapeamento bijetor em passe único** (quadrado → quarto de círculo / chanfro exato / octante de esfera), evitando colapso de faces nas tampas laterais e dupla compressão do raio.
- `emit_quad` atualizado para escolher automaticamente a diagonal que maximiza a menor área dos dois triângulos, eliminando T-junctions em arestas colineares de chanfro.
- Limite de suavidade da prévia 3D aumentado de `6` para `10` segmentos.
- Adicionada validação matemática em `test_single_edge_fillet_keeps_rest_sharp` garantindo raio exato (`4.800 mm`) e volume exato do quarto de cilindro removido.
- Versão atualizada para `0.2.1` no cabeçalho PEP 723 de `orca_fillet_plugin.py`.

### Principais arquivos alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `tests/test_fillet_geometry.py`
- `historico.md`

### Status dos testes
- `python -m unittest discover -s tests -v`: **15 testes executados, 15 OK** (`0.426s`, Python 3.12.6).

## 2026-12-23 — Modo interativo 3D estilo Fusion 360 (`0.2.0`)

### Resumo
- Evoluído o motor de geometria para suportar **regras independentes por aresta individual**:
  - **Cubo / Caixa:** todas as **12 arestas** podem receber seu próprio raio e estilo (`fillet` ou `chamfer`), mantendo arestas não selecionadas com quina viva de 90° e malha 100% fechada (*watertight*). Usa projeção iterativa (POCS) em grade alinhada às faces + cantos esféricos quando 3 arestas de fillet se encontram.
  - **Cilindro, Disco e Cone:** borda superior (`top`) e inferior (`bottom`) independentes (estilo e raio próprios).
- Adicionado **viewport 3D interativo offline** em HTML5 `<canvas>` dentro da aba **Arredondar** (arrastar para girar, scroll para zoom, duplo clique para resetar câmera), com renderização sombreada da malha real e **seleção clicável de arestas**.
- Adicionado painel de **Regras ativas** (aplicar `Fillet`, `Chanfro` ou `Remover` às arestas selecionadas, lista com remoção individual e atalhos *Todas*, *Topo*, *Base*, *Verticais*, *Limpar sel.*).
- Adicionada ação `preview` em `handle_ui_message` retornando a malha compacta para prévia 3D em tempo real.
- Versão atualizada para `0.2.0` no cabeçalho PEP 723 de `orca_fillet_plugin.py`.

### Principais arquivos alterados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `tests/test_fillet_geometry.py`
- `README.md`
- `historico.md`

### Status dos testes
- `python -m unittest discover -s tests -v`: **15 testes executados, 15 OK** (`0.343s`, Python 3.12.6).

## 2026-12-23 — Correção do cabeçalho PEP 723 e empacotamento em arquivo único (`0.1.0`)

### Resumo
- Diagnosticado no log do OrcaSlicer o erro `Side-loaded .py plugin is missing required PEP 723 metadata: 'name' is required`.
- Corrigida a tabela do cabeçalho PEP 723 de `[tool.orca]` para `[tool.orcaslicer.plugin]` (com `name`, `description`, `author`, `version` e `requires-python = ">=3.12"`).
- `orca_fillet_plugin.py` tornado **100% autocontido** (motor de geometria embutido diretamente no arquivo), evitando `ModuleNotFoundError` quando o OrcaSlicer copia apenas o `.py` selecionado para `orca_plugins`.
- Adicionado teste `test_pep723_header_and_standalone_file` validando o TOML do cabeçalho PEP 723 com `tomllib` e a ausência de import externo de `fillet_geometry`.

### Principais arquivos alterados
- `orca_fillet_plugin.py`
- `tests/test_fillet_geometry.py`
- `historico.md`

### Status dos testes
- `python -m unittest discover -s tests -v`: **11 testes executados, 11 OK** (`0.134s`, Python 3.12.6).

## 2026-12-23 — Versão inicial do plugin Arredondador de Primitivas (`0.1.0`)

### Resumo
- Criado o motor de geometria 3D em Python puro (sem dependências externas) para geração de malhas fechadas (*watertight*) com arredondamento (*fillet*) ou chanfro (*chamfer*) para primitivas: **Cubo/Caixa**, **Cilindro**, **Disco** e **Cone/Tronco de cone**.
- Criado o plugin oficial para **OrcaSlicer 2.4+** com metadados PEP 723, aba visual (`orca.pages` — aba **Arredondar**) com prévia 2D SVG em tempo real e leitura das peças da mesa (`orca.host.model()`), além de capability de script (`orca.script`).
- Exportação de arquivos **STL binário** prontos para substituição na mesa (**Substituir por STL**).
- Adicionada suíte de testes unitários com `unittest` validando volume positivo, ausência de arestas abertas (*manifold*), formato STL binário e handler de mensagens da UI.
- Adicionado `README.md` com instruções de instalação local e uso no OrcaSlicer.

### Principais arquivos criados
- `fillet_geometry.py`
- `orca_fillet_plugin.py`
- `tests/test_fillet_geometry.py`
- `README.md`
- `historico.md`

### Status dos testes
- `python -m unittest discover -s tests -v`: **10 testes executados, 10 OK** (`0.260s`, Python 3.12.6).

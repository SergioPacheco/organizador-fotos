# Organizador de fotos

Aplicação local para consultar, visualizar e reclassificar fotos dentro de uma biblioteca organizada em pastas.

## Executar

O diretório `organizador-fotos` deve ficar dentro da pasta que contém a biblioteca de fotos. O servidor usa a pasta pai do aplicativo como raiz da biblioteca.

```bash
cd organizador-fotos
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python3 servidor.py
```

Abra `http://127.0.0.1:8765`.

O servidor escuta somente em `127.0.0.1`. A aplicação move arquivos apenas dentro da pasta da biblioteca e registra movimentações em SQLite para permitir desfazer a última ação de fotos.

## Estrutura

- `01-Mestre-por-data/`: fotos com data EXIF válida.
- `90-Sem-metadado/`: fotos sem data, com data inválida ou que não puderam ser lidas.
- `02-Albuns-tematicos/`: destino dos álbuns classificados manualmente.
- `_Duplicados/`: quarentena existente, não alterada pelo indexador.
- `catalogo.sqlite3`: índice local, gerado automaticamente e ignorado pelo Git.
- `thumbnails/`: miniaturas geradas automaticamente e ignoradas pelo Git.

## Fluxo manual

1. Pesquise ou filtre as fotos.
2. Marque uma ou várias miniaturas.
3. Informe o nome do álbum.
4. Clique em `Reclassificar`, ou arraste a seleção para uma pasta no painel direito.
5. Confirme a movimentação.
6. Use `Excluir` para enviar fotos à `99-Lixeira`.
7. Use `Desfazer última` para reverter todas as fotos da última ação de movimentação ou exclusão.

O painel direito mostra as pastas de destino permitidas. Arrastar para uma pasta move apenas dentro da biblioteca.

A aplicação não consulta serviços externos nem converte coordenadas em cidades automaticamente.

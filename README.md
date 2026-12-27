# Organizador de fotos

Aplicação local para consultar, visualizar e organizar fotos dentro de uma biblioteca de arquivos.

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

O servidor escuta somente em `127.0.0.1`. A movimentação física de arquivos ocorre apenas dentro da biblioteca e as ações podem ser desfeitas pelo SQLite local.

## Organização

- `01-Mestre-por-data/`: fotos com data EXIF válida.
- `90-Sem-metadado/`: fotos sem data, com data inválida ou que não puderam ser lidas.
- `02-Albuns-tematicos/`: pastas legadas que são importadas como álbuns virtuais.
- `_Duplicados/`: quarentena existente, não alterada pelo indexador.
- `catalogo.sqlite3`: índice local, gerado automaticamente e ignorado pelo Git.
- `thumbnails/`: miniaturas geradas automaticamente e ignoradas pelo Git.

## Álbuns virtuais

Os álbuns são associações no SQLite. Criar ou excluir um álbum não move nem exclui arquivos. Uma foto pode pertencer a vários álbuns.

Na interface é possível:

1. Criar um álbum vazio ou a partir das fotos selecionadas.
2. Adicionar fotos a um álbum existente.
3. Remover fotos do álbum sem excluir os arquivos.
4. Renomear ou excluir o álbum sem afetar a biblioteca.
5. Escolher uma foto como capa.
6. Desfazer a última alteração de álbum.

As pastas continuam disponíveis para organização física. Arrastar fotos para uma pasta move os arquivos, e essa ação é diferente de adicionar fotos a um álbum.

## Outros fluxos

1. Pesquise ou filtre as fotos.
2. Selecione uma página ou fotos individuais.
3. Use `Excluir` para enviar fotos à `99-Lixeira`.
4. Use `Desfazer arquivo` para reverter a última ação física de movimentação ou exclusão.
5. Use `Atualizar índice` depois de alterações externas na biblioteca.

A aplicação não consulta serviços externos nem converte coordenadas em cidades automaticamente.

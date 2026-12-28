# Reserva de estoque por API

**Dois clientes tentam reservar três unidades cada. Só há quatro disponíveis.** Uma requisição recebe `201`, a outra recebe `409` e sobra uma unidade. O teste de concorrência reproduz esse cenário com duas conexões HTTP reais.

### Experimente em dois terminais

Com Python 3.10 ou superior, rode `python reservas.py` na pasta do projeto. Em outro terminal com Bash e curl, execute os comandos na sequência.

```bash
url=http://127.0.0.1:8080
curl "$url/estoque"
for i in 1 2; do
  curl -i -H 'Content-Type: application/json' \
    -d '{"id":"A","sku":"CABO-02","quantity":3}' "$url/reservas"
done
curl "$url/estoque"
curl -X DELETE "$url/reservas/A"
curl "$url/estoque"
```

Na primeira execução, o saldo de CABO-02 vai de **4 para 1** e volta a **4**. Uma repetição idêntica retorna o estado atual. O cancelamento mantém o ID ocupado para que uma mensagem atrasada não reative a reserva.

| Operação | Comportamento |
| --- | --- |
| `GET /estoque` | Consulta os saldos disponíveis por SKU |
| `POST /reservas` | 201 ao criar, 200 ao repetir, 409 se faltar saldo ou houver conflito de ID |
| `GET /reservas/A` | Consulta a reserva A, inclusive após o cancelamento |
| `DELETE /reservas/A` | Devolve o saldo uma única vez |

### Como o saldo é protegido

O SQLite adquire o bloqueio de escrita antes da consulta do identificador. A baixa condicional e a criação da reserva usam a mesma transação. Se a segunda operação falhar, o banco desfaz a primeira. É uma escolha simples para baixo volume, com um único escritor por vez.

Execute `python -m unittest -v` para verificar concorrência, reenvio, cancelamento, entradas inválidas e recursos inexistentes. Cada teste usa um banco temporário.

Demonstração local com estoque fictício. O arquivo `stock.db` persiste entre execuções. Use outro ID para uma nova reserva. O servidor não tem autenticação e deve permanecer local.

[Pedro Martins](https://github.com/Pedroxhmartins) · [Portfólio](https://pedroxhmartins.github.io/portfolio/)

# Projeto-Dev-Web-2 

# Oficina Central

Sistema web de ordens de serviço para oficina mecânica. O cliente deixa o carro, a oficina abre uma ordem, o mecânico atualiza o andamento (aberta, em andamento, aguardando peça, pronto para retirada, concluída) e o histórico fica registrado.

Projeto da disciplina Desenvolvimento de Sistemas Web II, IFPE Campus Paulista.

## Funcionalidades

- CRUD completo de clientes, veículos, mecânicos e ordens de serviço, pela interface web
- Lista de ordens com busca (placa, cliente, descrição) e filtro por status
- Página da ordem com o histórico de status
- Autenticação de usuários e logout pela navbar
- Validação das regras de negócio das ordens de serviço
- Publish-Subscribe com RabbitMQ: ao criar uma ordem ou mudar o status, o Django publica um evento na fila
- Notificador (microsserviço separado) que consome a fila e grava a notificação no MySQL
- Painel de notificações no sistema
- Contadores de ordens por status com cache Redis opcional e invalidação após alterações

## Tecnologias

| Tecnologia | Papel |
| --- | --- |
| Python 3.13 | Linguagem e runtime da aplicação |
| Django 6.1 | Framework web e padrão MVT |
| MySQL 8 | Banco de dados de ordens, cadastros, histórico e notificações |
| RabbitMQ | Fila durável para publicar e consumir eventos de ordens |
| Redis | Cache de contadores de status quando `REDIS_URL` é configurada |
| WhiteNoise | Servir arquivos estáticos da aplicação Django |
| Gunicorn | Servidor WSGI da aplicação web em contêiner |
| HTML, CSS, JavaScript e Bootstrap | Interface web responsiva |
| Docker Compose | Serviços locais e ambiente conteinerizado |
| GitHub Actions | Integração contínua com verificações e testes |

## Estrutura

```
oficina-central/
  config/              configurações do Django
  oficina/             app principal (models, views, urls, templates, static, signals, mensageria)
  notificador/         microsserviço que consome a fila
  Dockerfile           imagem da aplicação Django
  docker-compose.yml   MySQL, RabbitMQ e Redis para desenvolvimento
  docker-compose.prod.yml  serviços conteinerizados
  .env.example         exemplo das variáveis de ambiente
  requirements.txt     dependências do Python
  manage.py
.github/workflows/ci.yml  integração contínua (na raiz do repositório)
.github/workflows/deploy.yml  deploy na EC2 (na raiz do repositório)
```

## Como funciona o fluxo

1. O usuário cria uma ordem ou muda o status dela pela interface.
2. O Django grava no MySQL e registra uma linha no histórico.
3. Depois que a gravação é confirmada, o Django publica uma mensagem na fila `ordens_eventos` do RabbitMQ.
4. O Notificador, um processo separado, consome a mensagem e grava a notificação no MySQL.
5. A notificação aparece no painel **Notificações**.

## Regras de negócio

- Uma ordem concluída não pode ser reaberta.
- É obrigatório informar o valor estimado antes de marcar uma ordem como pronta ou concluída.
- Um veículo não pode ter mais de uma ordem ativa. São ativas as ordens abertas, em andamento ou aguardando peça.
- Um mecânico pode ter no máximo cinco ordens ativas.

## Arquitetura

```mermaid
flowchart LR
    GitHub["GitHub Actions: CI"] -->|CI concluída com sucesso na main| Deploy["Workflow Deploy"]
    Deploy -->|SSH: git pull e docker compose up --build -d| EC2
    subgraph EC2["AWS EC2: Ubuntu 24.04, us-east-1"]
      subgraph Containers["Docker Compose de produção"]
        Django["web: Django + Gunicorn + WhiteNoise"]
        MySQL["mysql"]
        RabbitMQ["rabbitmq"]
        Redis["redis"]
        Notificador["notificador"]
      end
    end
    Navegador -->|HTTP na porta 80| Django
    Django -->|consultas e gravações| MySQL
    Django -->|leitura e atualização do cache| Redis
    Django -->|publica eventos de ordens| RabbitMQ
    RabbitMQ -->|consome eventos de ordens| Notificador
    Notificador -->|grava notificações| MySQL
```

## Como rodar

Precisa de Python 3.13, Git e Docker Desktop aberto.

1. Clonar o repositório e entrar na pasta do projeto:

   ```
   git clone https://github.com/joaopaulomenezes01/Projeto-Dev-Web-2.git
   cd Projeto-Dev-Web-2/oficina-central
   ```

2. Criar e ativar o ambiente virtual e instalar as dependências:

   ```
   python -m venv .venv
   .venv\Scripts\activate          # Windows
   source .venv/bin/activate       # Linux/Mac
   pip install -r requirements.txt
   ```

3. Subir o MySQL, RabbitMQ e Redis:

   ```
   docker compose up -d
   ```

   Espere uns 20 segundos até o MySQL ficar pronto (`docker compose ps` mostra `healthy`).
   O painel do RabbitMQ fica em http://localhost:15672 (usuário e senha `guest`).

   O MySQL do Docker usa a porta **3307**, para não conflitar com um MySQL já instalado na 3306.

4. Criar as tabelas e um usuário:

   ```
   python manage.py migrate
   python manage.py createsuperuser
   ```

5. Iniciar o servidor web:

   ```
   python manage.py runserver
   ```

6. Em outro terminal, com o ambiente virtual ativo, iniciar o Notificador:

   ```
   python notificador/notificador.py
   ```

7. Abrir http://127.0.0.1:8000 e entrar com o usuário criado. Depois, cadastrar cliente, veículo e mecânico, criar uma ordem e mudar o status dela. A notificação aparece em **Notificações**.

Para usar o Redis local em vez do cache em memória, defina `REDIS_URL=redis://127.0.0.1:6379/1` no ambiente do processo Django antes de iniciar o servidor. Sem essa variável, não é necessário iniciar nem configurar o Redis.

## Configuração

Os padrões de desenvolvimento já funcionam com o `docker-compose.yml`. Para mudar, use variáveis de ambiente:

| Variável | Padrão |
| --- | --- |
| `DJANGO_SECRET_KEY` | chave de desenvolvimento incluída no projeto |
| `DJANGO_DEBUG` | `1` |
| `DJANGO_ALLOWED_HOSTS` | vazio |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | vazio |
| `DB_NAME` | `oficina_central` |
| `DB_USER` | `root` |
| `DB_PASSWORD` | `root` |
| `DB_HOST` | `127.0.0.1` |
| `DB_PORT` | `3307` |
| `RABBITMQ_HOST` | `localhost` |
| `RABBITMQ_USER` | `guest` |
| `RABBITMQ_PASSWORD` | `guest` |
| `RABBITMQ_FILA` | `ordens_eventos` |
| `REDIS_URL` | não definida; usa cache em memória |

## Rodar com Docker Compose de produção

Este Compose prepara os contêineres para execução local; não faz deploy em nuvem.

1. Na pasta `oficina-central`, copie `.env.example` para `.env` (`Copy-Item .env.example .env` no PowerShell ou `cp .env.example .env` no Linux/macOS).
2. Edite `.env`: defina uma chave secreta e senhas próprias, ajuste `DJANGO_ALLOWED_HOSTS` e `DJANGO_CSRF_TRUSTED_ORIGINS` para os endereços usados.
3. Construa e inicie os serviços:

   ```
   docker compose -f docker-compose.prod.yml up --build -d
   ```

   O MySQL, RabbitMQ, Redis, Django/Gunicorn e Notificador são iniciados. O serviço web aguarda o MySQL ficar saudável e executa `migrate` antes de iniciar o Gunicorn. RabbitMQ e Redis não expõem portas ao host.

4. Crie o primeiro usuário e acompanhe os serviços:

   ```
   docker compose -f docker-compose.prod.yml exec web python manage.py createsuperuser
   docker compose -f docker-compose.prod.yml logs -f web notificador
   ```

   A aplicação fica disponível em http://localhost:8000. O arquivo `.env` é ignorado pelo Git; use `.env.example` apenas como modelo e não armazene segredos nele.

## Testes

```
python manage.py test
```

Os testes usam um banco temporário (o MySQL do Docker precisa estar de pé) e não precisam do RabbitMQ.

## Deploy em nuvem (AWS EC2)

A aplicação roda em uma instância EC2 com Ubuntu 24.04 na região `us-east-1`, associada a um IP elástico. O site está acessível em http://50.16.57.20.

O arquivo `oficina-central/docker-compose.prod.yml` sobe estes containers no servidor:

- `mysql`: banco de dados, com os dados persistidos no volume `mysql_data`.
- `rabbitmq`: fila de eventos.
- `redis`: cache.
- `web`: aplicação Django servida por Gunicorn, com arquivos estáticos via WhiteNoise; a porta 80 do servidor é mapeada para a porta 8000 do container.
- `notificador`: microsserviço que consome eventos do RabbitMQ.

### CI/CD

1. O workflow `.github/workflows/ci.yml` roda nos eventos `push` e `pull_request`, incluindo pushes na `main`. Ele instala as dependências, coleta os arquivos estáticos e executa `manage.py check` e `manage.py test`.
2. Quando a execução da CI na `main` termina com sucesso, o workflow `.github/workflows/deploy.yml` conecta-se à EC2 por SSH, executa `git pull origin main` e roda `docker compose -f docker-compose.prod.yml up --build -d`. O workflow também pode ser iniciado manualmente (`workflow_dispatch`).

### Configuração e secrets

As variáveis de ambiente da aplicação ficam no arquivo `.env` do servidor; `oficina-central/.env.example` serve como modelo. O `.env` não é versionado. O deploy usa os secrets `EC2_HOST`, `EC2_USER` e `EC2_SSH_KEY`, configurados no GitHub. Não armazene valores de secrets, senhas ou chaves no repositório.

### Observação sobre o ambiente

O projeto usa o AWS Academy Learner Lab, que desliga a instância ao fim de cada sessão. Para acessar a aplicação, inicie o lab e ligue a instância EC2. Os containers voltam a subir por causa da política `restart: always`, e os dados persistem no volume do MySQL.

## Observações

- Se o RabbitMQ estiver fora do ar, a ordem é salva normalmente e só a notificação deixa de ser gerada.
- Se o Notificador estiver parado, as mensagens ficam na fila e viram notificações quando ele voltar.
- Excluir um cliente exclui também os veículos dele e as ordens ligadas a eles.
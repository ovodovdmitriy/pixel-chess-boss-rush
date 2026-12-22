# Chess Boss Rush

Учебное веб-приложение по дисциплине «Безопасность вычислительных систем». В Chess Boss Rush можно играть против Stockfish на пяти уровнях сложности, сохранять и продолжать партии, просматривать историю ходов и личные рекорды.

На примере шахматного приложения реализованы микросервисная архитектура, разграничение доступа, отказоустойчивость, балансировка, сетевые средства защиты и мониторинг (этапы 1–10 задания).

## Запуск

Для работы нужны Docker Engine и Docker Compose v2 либо Docker Desktop с Linux-контейнерами. Рекомендуется выделить Docker 12–16 ГБ оперативной памяти и иметь 25–30 ГБ свободного места на диске. При первой сборке необходим доступ в Интернет.

Из каталога проекта:

```bash
docker compose config -q
docker compose up -d --build
docker compose ps -a
```

Первый запуск занимает несколько минут. Сервисы `secrets`, `bootstrap`, `rabbit-init`, `monitor-secrets`, `monitor-pg-init`, `elk-init` после успешной инициализации завершаются с кодом 0. Compose автоматически подключает `docker-compose.override.yml`, в котором настроены мониторинг и журналирование.

| Интерфейс | Адрес | Учётная запись |
|---|---|---|
| Шахматы | https://localhost:8443 | Регистрация или admin |
| Grafana | https://localhost:3000 | admin |
| Prometheus | https://localhost:9090 | monitor |
| Kibana | https://localhost:5601 | monitor |
| Уведомления | https://localhost:5601/notifications | monitor |

Пароли создаются при первом запуске и хранятся в Docker volumes:

```bash
# Администратор приложения
docker compose run --rm --no-deps --entrypoint cat secrets /secrets/admin_pw
# Grafana
docker compose run --rm --no-deps --entrypoint cat monitor-secrets /grafana-secrets/admin_password
# Prometheus, Kibana и уведомления
docker compose run --rm --no-deps --entrypoint cat monitor-secrets /monitor-auth/password
```

Для входа в шахматы под обычным пользователем можно зарегистрироваться на сайте (логин из 3–32 латинских букв, цифр или подчёркиваний, пароль от 8 символов). Пароль Grafana из тома действует при первоначальной настройке; если он менялся через интерфейс, используйте актуальный пароль.

### HTTPS

При запуске создаётся локальный удостоверяющий центр. Для проверки HTTPS экспортируйте его публичный сертификат:

```bash
docker compose cp edge:/run/chess-secrets/tls/ca.crt ./chess-ca.crt
curl --cacert chess-ca.crt https://localhost:8443/api/hello
```

Для работы без предупреждений браузера импортируйте этот CA в доверенные корневые сертификаты своего компьютера. После завершения лабораторной работы его можно удалить. Закрытые ключи из контейнеров экспортировать не нужно.

## Архитектура

```mermaid
flowchart TD
  U[Браузер] -->|HTTPS / WSS| E[HAProxy edge: TLS, ACL]
  E --> W[WAF: rate limiting]
  W --> M[NGINX + ModSecurity]
  M --> H[HAProxy app-proxy]
  H --> F[Frontend]
  H --> FW1[Firewall 1]
  H --> FW2[Firewall 2]
  FW1 --> A1[FastAPI main1]
  FW2 --> A2[FastAPI main2]
  A1 & A2 --> R[Redis]
  A1 & A2 --> S[Stockfish engine]
  A1 & A2 --> P[HAProxy data-proxy]
  P --> PG[PostgreSQL / Patroni ×3]
  PG <--> D[etcd ×3]
  P <--> WK[Worker]
  WK <--> B[RabbitMQ ×3]
  P --> BK[Backup]
```

| Компонент | Назначение |
|---|---|
| Frontend | HTML, CSS, JS; доска, история, рейтинг сложности, сохранённые партии |
| Main | FastAPI, python-chess, проверка правил, JWT и RBAC; два экземпляра |
| Engine | Постоянный процесс Stockfish с ограничением времени поиска |
| PostgreSQL / Patroni / etcd | Хранение данных, синхронная репликация, выбор лидера |
| Redis | Кэш состояния партии по UUID и версии; TTL 1 час |
| RabbitMQ / Worker | Quorum-очередь, transactional outbox и обработка событий |
| HAProxy | Входной TLS-прокси, балансировка API и выбор ведущей БД |
| Firewall / WAF | iptables, IP ACL, ограничение частоты запросов, фильтрация SQLi/XSS |
| Prometheus / Grafana | Метрики инфраструктуры и приложения |
| Filebeat / Logstash / Elasticsearch / Kibana | Централизованный сбор, поиск событий и уведомления |

Ходы игрока и компьютера проверяются на сервере и сохраняются одной транзакцией. Версия партии защищает от параллельных и повторных обновлений. Доска использует локальные SVG, плавное перемещение и WSS, поэтому каждый ход не требует новой загрузки страницы. Уровни Stockfish приблизительные, это не официальный рейтинг Elo.

## Структура репозитория

- `frontend/`, `main/`, `engine/`, `worker/` — приложение.
- `postgres/` — схема SQL и запуск Patroni.
- `infra/`, `waf/` — прокси, firewall, сертификаты и резервное копирование.
- `monitoring/` — мониторинг, обработка журналов и уведомления.
- `scripts/`, `tests/` — сценарии проверки.

Если меняется frontend, соберите локальный HTML заново (скрипт также пересчитывает CSP):

```bash
python3 frontend/bundle.py frontend/dist
docker compose up -d --no-build --no-deps --force-recreate frontend
```

## Проверки и документация

- [DEFENSE.md](DEFENSE.md) — порядок демонстрации всех десяти этапов.
- [SECURITY.md](SECURITY.md) — сегментация, RBAC, TLS, WAF.
- [RELIABILITY.md](RELIABILITY.md) — отказоустойчивость и целевые показатели.
- [MONITORING.md](MONITORING.md) — Prometheus, Grafana и ELK.
- [TEST_REPORT.md](TEST_REPORT.md) — результаты испытаний и ограничения.
- [ASSETS.md](ASSETS.md) — лицензия шахматных фигур.

## Обслуживание

```bash
docker compose ps -a
docker compose logs --tail=80 pg1 pg2 pg3
docker compose logs --tail=80 filebeat logstash waf modsecurity
docker compose down
```

Обычная остановка сохраняет данные, пароли и резервные копии в именованных томах. Команда `docker compose down -v` удаляет эти данные и предназначена только для полного сброса стенда.

Используются подсети 172.28.10.0/24–172.28.25.0/24. При конфликте с VPN или другой Docker-сетью адреса необходимо менять согласованно с правилами фильтрации и конфигурацией Patroni. Имя Compose-проекта — `chesssite`; от него зависят фильтры журналирования и сценарии проверки.

Стенд рассчитан на один учебный Docker-хост. Отказоустойчивость реализована для отдельных контейнеров, а не физического сервера. Внешняя публикация без дополнительной настройки TLS, защиты внутренних соединений и резервного копирования не предусмотрена.

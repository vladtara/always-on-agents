# Лабораторна робота №4. Alwayson, AX та AX Studio

[PDF для здачі](lab-04.pdf) · [Перевірки MCP і sandbox](evidence/access.json) · [Звіт через Xray](evidence/report.json) · [Прямий запуск](evidence/direct.json)

Розгорнув [abox на гілці feat/ax-studio](https://github.com/den-vasyliev/abox/tree/e5ee3968ec8513e5c064afd7fb1c461a049d31c3)
на локальному Linux із Docker та OpenTofu. У кластері kind працювали три вузли
Kubernetes v1.37.0, Substrate 1.0.1, alwayson 0.1.1 і Xray 2.12.0.
Для [AX](https://github.com/google/ax) та [AX Studio](https://github.com/agentexecutor/studio#quick-start)
використано версію `v0.4.0-rc.2`. Окремий чарт Ego 0.8.3 був недоступний у GHCR.
Він не потрібен для цих перевірок.

## Як відтворити в GitHub Codespaces

Відкрий [новий Codespace](https://codespaces.new/vladtara/always-on-agents) з 4 ядрами
й 16 ГБ RAM. Потрібні Docker, kubectl, Helm і Python 3.11+. Залиш порти приватними.
Використовуй чисте середовище без наявного кластера `abox` і ключів провайдерів.
Запусти з кореня репозиторію в Bash.

```bash
abox=$(mktemp -d)
git clone --branch feat/ax-studio https://github.com/den-vasyliev/abox.git "$abox"
git -C "$abox" checkout --detach e5ee3968ec8513e5c064afd7fb1c461a049d31c3
env -u OPENAI_API_KEY -u GEMINI_API_KEY -u MCP_XRAY_TOKEN -u GITHUB_PERSONAL_ACCESS_TOKEN make -C "$abox" run
export PATH="$HOME/.ax/bin:$PATH"
bash labs/04/demo.sh "$abox"
(cd labs/04 && python3 -m unittest -v)
```

[Демо](demo.sh) розраховане на один запуск після створення кластера.
Воно замінює ключі Xray, повторно створює навчального актора `alwayson`
і залишає результати в `labs/04/.venv/`. Порт 8080 потрібен для Studio,
18099 і 18787 для локальних тунелів. Якщо Studio зупинилася, виконай
`make -C "$abox" studio`. Якщо `kube-proxy` повідомляє про вичерпаний ліміт
inotify, перевір `sysctl fs.inotify.max_user_instances`. Для локального
запуску вистачило тимчасово збільшити значення зі 128 до 512.

## Доступ агента

| MCP | Виправлення та перевірка |
| --- | --- |
| Xray | [Скрипт](xray.sh) передає `tenants` рядком. Deployment отримує окремий ключ через Secret, а AX Gateway підставляє ключ актора. Для `alwayson` і `alwayson-ate` пройшли `remember`, `recall`, `forget`. |
| Kubernetes | Вбудований сервер працює з `read_only = true`. Через stdio в контейнері агента викликано `namespaces_list` і знайдено чотири потрібні простори імен. |
| GitHub | [Патч](patch.py) монтує сертифікати CA в Pod. Після виправлення TLS штатний сервер без дійсного PAT повертав 401. У Deployment підключено [власний MCP](public_gh.py) на loopback для двох публічних файлів abox. SHA-256 отриманого `releases/alwayson.yaml` збігся з локальною копією. |

[Перевірка](verify.py) розрізняє реєстрацію інструментів та виконання запитів.
В AX-акторі штатний GitHub MCP зареєстрував 27 інструментів. Авторизовані
запити до GitHub із цього актора й генерацію відповідей Gemini не тестував.
Не публікуй необроблені журнали Xray або повний опис Task із параметрами доступу.

## Sandbox і контролери

Образ GCR зі старого прикладу повернув `DENIED`. Використав
[приклад Google з Alpine за digest](https://github.com/google/ax/blob/f334d29fed443e32c99cc85ca35a554907f40c17/examples/simple.yaml).
У цій версії CLI `ax apply` створює Task у стані Suspended. Після `ax resume`
Substrate призначає актора на один із двох воркерів gVisor пулу `ax-pool`.
Під час першого старту воркери не зареєструвалися до готовності API.
Після перезапуску Deployment пулу обидва стали Ready.

У Studio на порту 8080 вибери `kind-abox` → `default` → `simple-task`.
У журналі видно `test`. Перевірка через API Studio підтвердила вивід
і стан Running. Файл у `/workspace`, записаний через `ax ssh`, пережив
`suspend` і `resume`. Перевірити стан з термінала можна так.

```bash
ax --context kind-abox get tasks
kubectl --context kind-abox -n default get workerpool ax-pool
ax --context kind-abox ssh simple-task -- ls -la /workspace
```

## MAX. Звіт через п’ять хвилин

[Обробник](worker.py) працює поруч з агентом через його пам’ять Xray.
Демо записує `cluster report in 5 min` як нотатку `ax-request-<id>`.
Для готової нотатки агента можна передати `--title ax-request-<id>` замість
`--command` за відкритого тунелю до Xray. Обробник приймає лише цю форму
запиту з інтервалом 1–60 хвилин.

[Планувальник](report.py) створює Task, чекає визначений час і відновлює актора.
Локальний процес збирає лічильники вузлів і Pod через kubectl. Актор записує
їх у `/workspace/cluster-report.txt` і повертається до Suspended. Обробник
записує `ax-result-<id>` на одну годину та повторно читає його для перевірки.
Таймер працює в одному процесі. Після аварійного завершення запит потрібно повторити.

Після перегляду результатів у тому самому терміналі закрий Studio, виконай
`ax tunnel stop kind-abox` і `make -C "$abox" down` для видалення навчального
кластера. Зупини Codespace.

# Лабораторна робота №2. Як знайти правильний образ atecontroller

**Для конфігурації курсу потрібен `ghcr.io/kagent-dev/substrate/atecontroller:v1.0.1`.**
У [маніфесті abox](https://github.com/den-vasyliev/abox/blob/b29cb3beda905af1594107a5eadd5c197cf3ea29/releases/substrate.yaml)
Flux посилається на Helm-чарт `substrate:1.0.1`. Шаблон
`templates/ate-controller.yaml` використовує компонент `atecontroller`.
Значення `image.tag` порожнє, тому функція `substrate.componentImage` бере
`appVersion` із `Chart.yaml`. Тут це **v1.0.1** з префіксом `v`.

[PDF для здачі](lab-02.pdf) · [Звіт агента](evidence/report.json) · [Перевірка образу](evidence/probe.json) · [Промпт](prompt.md)

## Як працює агент

Обрано варіант із власним [агентом](agent.py). Навичка `diagnose` виконує
задану послідовність перевірок через дві MCP-сесії stdio на Python SDK.
Виклики детерміновані, без LLM та персонального токена GitHub.

| MCP-сервер | Інструмент | Що перевіряє |
| --- | --- | --- |
| [k8s](k8s.py) | `inspect_controller` | Читає Deployment, його ReplicaSet, Pod і події Warning через kubectl. |
| [gh](gh.py) | `course_image` | Читає файл GitHub за SHA коміту, знаходить чарт і генерує Deployment через Helm із параметрами Flux. |
| [gh](gh.py) | `check_manifest` | Запитує OCI-маніфест у [GitHub Container Registry](https://github.com/kagent-dev/substrate/pkgs/container/substrate%2Fatecontroller) і звіряє SHA-256 отриманих байтів із заголовком реєстру. |

## Відтворення у GitHub Codespaces

[Створити Codespace для main](https://codespaces.new/vladtara/always-on-agents).
Команди для термінала з кореня репозиторію

```bash
cd labs/02
bash demo.sh
```

Сценарій використовує Docker, kubectl, Helm і Python з образу Codespaces.
Він створює `.venv`, за потреби завантажує kind для Linux amd64, перевіряє
контрольну суму й готує окремий кластер з одним вузлом `aoa-lab02`.
Ця назва зарезервована для демо. Kubeconfig та результати залишаються
в `.venv/`. Сценарій можна повторити в тому самому Codespace.

[Тестовий Deployment](demo.yaml) навмисно використовує тег без `v`.
Це відтворення помилки з лекції на власному прикладі. Демонстраційний
сценарій створює ресурси, а інструменти агента лише читають дані.

```bash
# З термінала в labs/02
.venv/bin/python -m unittest -v
export KUBECONFIG="$PWD/.venv/kubeconfig"
.venv/bin/python agent.py --watch
# Після перевірки зупини спостереження через Ctrl+C
bash demo.sh down
```

У режимі `--watch` агент опитує Kubernetes кожні 10 секунд і запускає
діагностику при зміні стану. Команда `down` видаляє тестовий кластер.
Після завершення зупини Codespace.

## Результати локального запуску

Перевірено в Docker з kind v0.30.0, Kubernetes v1.34.0 та Helm v3.19.0.
Віддалений Codespace не запускався. Для відтворення збою достатньо одного
Deployment без повного встановлення Substrate.

| Перевірка | Результат |
| --- | --- |
| Поточний тег `1.0.1` | Pod перейшов у `ImagePullBackOff`. GHCR повернув HTTP 404, `MANIFEST_UNKNOWN`. |
| Очікуваний тег `v1.0.1` | HTTP 200. Індекс містить `linux/amd64` і `linux/arm64`. |
| [Контрольний Pod](probe.yaml) | Kubernetes завантажив образ і виконав `--help`. Фаза `Succeeded`, код виходу 0. |

Digest індексу GHCR збігся з `imageID` контрольного Pod.

```text
sha256:7a535bc5fe22e4db18d7444ecb2d4da9c5d344e69383ca79347932790b724829
```

**Висновок.** У демо помилку спричинив відсутній тег. У кластері під
керуванням Flux слід виправити джерело конфігурації або прибрати хибне
перевизначення `image.tag`. Перевірка з `--help` підтверджує доступність
і запуск бінарного файлу. Для перевірки готовності всього контролера
потрібна решта компонентів Substrate.

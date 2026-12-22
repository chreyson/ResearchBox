# ResearchBox

个人使用的中文论文检索与 PDF 阅读工作台。Next.js 静态前端与 FastAPI 使用同一个本地地址。首次使用可以直接搜索、上传、阅读和做笔记，AI 功能需要在「模型设置」里配置服务。

## Windows 本机启动

使用 Python 3.11 或 3.12、Node.js 24 和 npm。在项目根目录运行以下命令。

~~~powershell
.\start.ps1
~~~

打开 [ResearchBox](http://127.0.0.1:8765)。在当前窗口按 Ctrl+C 可以优雅停止。首次启动会安装依赖并构建前端。前端源码或依赖变更后运行 `./start.ps1 -Build`。端口可通过 `-Port 8767` 修改。

也可以在另一个 PowerShell 窗口管理服务。

~~~powershell
.\start.ps1 -Status       # 查看状态
.\start.ps1 -Stop         # 停止当前项目的服务
~~~

### 注册 `researchbox` 命令

如果希望以后直接在终端输入 `researchbox` 启动，可以先在项目根目录运行安装脚本。

~~~powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
~~~

安装脚本会在当前 Windows 用户的本地目录注册启动命令，并记录当前项目位置。安装完成后请打开一个新的终端窗口，然后运行：

~~~powershell
researchbox
~~~

启动后可以在另一个终端中使用以下命令管理服务。关闭浏览器页面不会停止后端。

~~~powershell
researchbox -Status       # 查看状态和 PID
researchbox -Stop         # 停止默认端口 8765
researchbox stop          # 同上，也支持自然语言式命令
~~~

前端代码或依赖发生变化时，使用 `-Build` 重新构建。也可以用 `-Port` 修改端口。

~~~powershell
researchbox -Build
researchbox -Port 8767
~~~

macOS 和 Linux 同样支持 `researchbox status` 和 `researchbox stop`。直接运行项目目录下的 `./start.sh stop` 也可以停止服务。

该命令只注册启动脚本，不会复制或上传 `data/`、论文 PDF、数据库和密钥。项目目录移动后，请在新位置重新运行 `install.ps1`。

在已有虚拟环境和构建产物时，也可直接运行以下命令。

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
~~~

macOS 和 Linux 的启动步骤如下。

~~~sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
(cd web && npm ci && npm run build)
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
~~~

### macOS 和 Linux 注册 `researchbox` 命令

在项目根目录运行安装脚本：

~~~sh
chmod +x install.sh start.sh
./install.sh
~~~

安装完成后打开一个新的终端窗口，就可以直接启动：

~~~sh
researchbox
~~~

前端代码或依赖发生变化时，使用 `-Build` 重新构建。也可以用 `-Port` 修改端口。

~~~sh
researchbox -Build
researchbox -Port 8767
~~~

该命令只注册启动脚本，不会复制或上传 `data/`、论文 PDF、数据库和密钥。项目目录移动后，请在新位置重新运行 `install.sh`。

## 使用

### ResearchBox CLI

ResearchBox 提供独立的 `researchbox-cli` 命令，方便 Codex、自动化脚本和其他 agent 调用论文库与 AI 阅读能力。它通过 HTTP API 连接正在运行的 ResearchBox，不会直接读写数据库。默认地址是 `http://127.0.0.1:8765`，也可以设置 `RESEARCHBOX_URL` 或传入 `--url`。

所有支持 `--json` 的命令都返回机器可解析的 JSON。`read` 默认把 AI 回答按流式文本输出，`--json` 返回最终消息，`--events` 输出完整的 NDJSON 事件流。多个 agent 可以分别设置 `RESEARCHBOX_AGENT_ID`，它会作为默认会话 ID，避免相互混用阅读上下文，也可以显式传入 `--conversation`。

~~~sh
researchbox-cli health --json
researchbox-cli search "urban heat island" --ai --json
researchbox-cli papers list --stage reading --json
researchbox-cli papers import https://doi.org/10.1000/example --no-queue --json
researchbox-cli papers text PAPER_ID --page 1 --page 2 --json
researchbox-cli papers ocr PAPER_ID --status --json
researchbox-cli papers ocr PAPER_ID --install --json
researchbox-cli papers ocr PAPER_ID --json
researchbox-cli papers ocr PAPER_ID --stop --json
researchbox-cli read PAPER_ID "总结这篇论文的主要贡献" --conversation agent-1
researchbox-cli conversations list PAPER_ID --json
researchbox-cli notes set PAPER_ID --file notes.md --json
researchbox-cli api GET storage --json
~~~

在 Windows 上重新运行 `install.ps1` 后会同时安装 `researchbox` 和 `researchbox-cli`。macOS 和 Linux 重新运行 `install.sh` 即可。未安装命令时，也可以直接运行 `python researchbox_cli.py --help`。

`api` 子命令是通用兜底入口，可以调用 ResearchBox 当前暴露的任何 API。例如，`researchbox-cli api POST papers/PAPER_ID/highlights --body '{"page":1,"text":"...","rects":[[0.1,0.1,0.2,0.03]]}' --json`。因此新增网页功能时，agent 不必等 CLI 增加专用封装即可使用。

- **发现论文** 支持关键词、标题、DOI、arXiv 编号、`PMID:12345`、OpenAlex W 编号、Semantic Scholar 40 位论文 ID。普通检索会并发访问所选来源，标识符检索会直达对应数据库。每个来源每个检索词最多取前 12 篇，缓存 15 分钟。年份、来源和 PDF 筛选作用于已返回的结果。
- **精选论文** 在首页描述你的研究方向、阶段和具体需求，选择近 7、30（默认）或 90 天，点击「生成推荐」。当前模型提取检索词，工作台向五个来源发起请求，排除没有完整日期、过期或未来的记录，去重后由模型从前 10 个候选中选出相关论文并解释原因。按时间从新到旧展示，Crossref 使用在线发表日期，arXiv 使用首次提交日期。推荐基于来源收录和可用性，无法保证覆盖全部新论文。
- 研究描述会发送给当前模型，检索词会发送给学术数据库。成功后描述和结果保存在本地数据库。可随时「编辑研究情况」或「更新推荐」。更新时重新检索，失败时保留上次结果。打开页面不会自动调用模型。
- **删除文献** 在「我的文献库」点击论文右侧的垃圾桶并确认。会删除应用内的 PDF 副本、笔记、高亮、阅读记录和对话，同时从队列与收藏移除。操作不可撤销，原始文件及已有备份不变。正在下载时请等下载结束。论文仍可能出现在公开搜索和精选推荐里。
- **AI 搜索** 将问题改写为两个英文检索式，按标题、摘要、来源和可用全文初排，模型再对前 10 个候选排序并说明理由。其余结果标示检索词匹配。模型排序失败时仍保留数据库结果。部分数据库可能限流，可在根目录的 .env 配置 OPENALEX_API_KEY 和 S2_API_KEY。
- **导入论文** 可输入论文编号、网页或 PDF 链接，也可拖入本机 PDF。网页导入读取标准 citation 元数据。没有公开 PDF 时，可在详情里上传有权使用的文件。网络下载仅访问公网、校验每次重定向并限制文件为 50 MB。最多支持 1200 页，受密码保护的 PDF 需先自行解锁。
- **阅读** 支持缩放、页码、正文搜索、选区解释与翻译、带批注的高亮、自动保存的笔记和对话。选区限定在单页。阅读进度和高亮按 PDF 实际页序保存。扫描件可按需运行本地 OCR。回答引用的页码会校验是否来自提供给模型的片段，但仍需自行核对论断。模型没有明确标注页码时，只列出检索参考页。回答失败时可以保留问题后重新尝试，已有回答可以复制或重新生成。
- **文献库全文检索** 会对标题、作者、摘要、期刊、正文、笔记、高亮和 DOI 等字段进行加权排序，并显示命中摘要。搜索 API 和 CLI 的 `papers list --query` 使用同一套排序。
- **跨论文比较** 可以从文献库选择 2 至 8 篇已导入论文，流式生成带比较表的 Markdown 回答，并按论文编号和页码标注证据。CLI 支持 `researchbox-cli compare PAPER_ID_A PAPER_ID_B --stream`。
- **引用管理** 支持在阅读器复制 BibTeX、下载 RIS，也可以从文献库批量导出 JSON、BibTeX 或 RIS。API 提供 `/api/papers/{id}/citation`、`/api/citations?ids=...` 和 `/api/export?format=...`。
- **研究整理** 文献库中的论文可以标记为待处理、阅读中、已读、稍后或已归档。阅读器会在打开论文时记录为阅读中，可在顶部直接标记已读。AI 回答可以一键加入论文笔记，保留回答和引用页码。
- **保存搜索** 搜索结果页可以保存关键词、来源、AI 模式、排序和筛选条件。保存的搜索会出现在侧栏和搜索历史弹窗中，可再次运行或删除。
- **推荐反馈** 精选论文支持标记为感兴趣或不感兴趣。已读和不感兴趣的推荐会从后续同一研究描述的更新中排除，避免反复出现。
- **缓存与成本** 相同模型、同一论文上下文和同一问题会优先命中本机内存缓存，缓存只保存在当前进程内，不会把提示词写入磁盘。支持解析 OpenAI、Anthropic、Gemini 返回的输入、输出、缓存读取和缓存写入 Token。模型设置的调用记录中可以查看缓存读取率和本地命中次数。阅读过程也会显示本次输入、输出和缓存读取情况。首次请求仍会产生正常模型费用，厂商返回的缓存计费规则以厂商为准。
- **论文阅读助手** 在提问后显示检索、选段、调用模型和核对页码的进度。点击页码可回看原文，回答后可以展开「阅读过程」。模型可根据需要额外在当前论文按关键词检索或按页查阅一次，此时会再调用一次模型。助手只访问当前论文的提取文本和相关对话。点击方形按钮可中止等待并保留问题，离开阅读器会取消进行中的请求。模型服务端仍可能计费。
- **模型等待时间** 单次模型调用的读取超时为 10 分钟，连接超时为 30 秒。上游网关可能提前中断。遇到错误可以保留问题并切换厂商后重新发送。
- **数据位置** 默认使用 data/library.db 和 data/pdf/。最近搜索保存在浏览器本地，可在侧栏历史中清除。工作台按单用户设计，没有登录鉴权。请保持本地访问，避免将端口直接暴露到公网。

## 更改存储位置

本机单进程 SQLite 模式下，从侧栏或模型设置打开「数据存储」。点「浏览」选择空文件夹，也可填写绝对路径。请使用仅自己有权读写的私有目录。系统文件夹选择器需要图形桌面和 Python Tk 支持。Docker、外部数据库和独立队列部署由管理员配置数据卷。

完成正在进行的问答或下载后，点击「复制并切换」。应用会备份 SQLite 数据库，复制受管理的 PDF 和本地主密钥，检查数据库完整性和 PDF 哈希，然后切换到新位置。使用环境变量 MASTER_KEY 时仍需保留原变量。原数据留作备份，后续修改只写入新位置。最近搜索继续保存在浏览器中。

默认使用项目根目录下的 `.researchbox-location` 记录新路径。如设置了 DATA_DIR，则用该目录下的 `.location`。请保留此文件。启动和归档均读取这个位置。新磁盘离线时，请先重新连接再启动应用。

## 自定义 API

1. 在「模型设置」点击「添加厂商」，填写厂商名称、接口协议、Base URL 和 API Key。不同网关、不同账号可以分别建立厂商。
2. 保存厂商后，手动输入厂商提供的模型名称 或点击「获取模型列表」。模型列表由对应厂商提供，部分网关不支持此功能。添加模型只需名称。
3. 在同一厂商下反复点击「添加模型」可共用一套密钥。模型旁的插头按钮会发起测试请求，测试不会切换当前模型。
4. 尚无启用模型时，添加厂商的首个模型会自动启用。以后可在列表点「启用」，也可以在 AI 搜索或阅读器的分组菜单按厂商或模型名称搜索，使用方向键和回车切换。切换会同时影响后续 AI 搜索和阅读请求。移除正在使用的模型或厂商后需要重新选择。
   在模型选择弹窗底部可以设置思考强度，分为关闭、低、中、高。设置保存在当前启用的厂商中，切换模型时会沿用。ResearchBox 只会向已知支持该能力的模型发送对应参数，普通模型会忽略该设置。较高强度通常会增加输出 Token 和费用。
   
旧版配置按原记录分别显示为单模型厂商，名称默认取接口域名，避免混用不同账号的密钥。

| 协议 | Base URL 示例 | 自动拼接的路径 |
| --- | --- | --- |
| OpenAI 兼容 | https://api.openai.com/v1 | /chat/completions |
| Anthropic | https://api.anthropic.com/v1 | /messages |
| Google Gemini | https://generativelanguage.googleapis.com/v1beta | /models/{model}:generateContent |
| 本地 OpenAI 兼容模型 | http://127.0.0.1:11434/v1 | /chat/completions |

远端地址需用 HTTPS。本地免密服务可不填 Key。模型名称按服务商提供的 ID 填写，Base URL 需包含版本前缀。连接测试和 AI 操作可能产生服务费用。选择外部模型时，问题、检索候选信息或相关论文片段与部分历史会发送给该模型。普通搜索会将关键词发送给学术数据库。自有模型可避免把论文内容发往外部模型服务。

后端使用 Fernet 加密模型密钥。主密钥由 MASTER_KEY 提供，未配置时首次启动生成 data/master.key。请限制数据目录的访问权限，能同时读取数据库和主密钥的人可以解密凭据。调用记录保留模型、任务、时间、用量及脱敏错误。导出的文献库 JSON 不含密钥或 PDF。

### 本地扫描件 OCR

打开已导入的 PDF，阅读器会提示没有文字层的页数。首次点击「下载并识别」会从 Tesseract 官方 `tessdata_fast` 仓库获取英文和简体中文语言包并在本机校验。以后点击「本地识别」即可离线使用。引擎由 Python 依赖 PyMuPDF 提供，无需另装 Tesseract 程序、配置 API Key 或使用显卡。已安装旧版本的用户请先更新依赖并重新构建前端。

- **离线安装** 可手动将官方 [eng.traineddata](https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata) 和 [chi_sim.traineddata](https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/chi_sim.traineddata) 放入项目 `data/tessdata/`，然后刷新阅读器。自定义 `DATA_DIR` 时使用其下的 `tessdata/`，Docker 中为 `/data/tessdata/`。也可将 `TESSDATA_PREFIX` 设为已有语言包所在目录。只放一个文件时可用对应语言识别。语言包独立于文献库，切换文献库目录时不会移动。
- **后台任务** 每次处理一篇，逐页提交。离开阅读器后任务继续，点击「停止」会在当前页结束后暂停。重新打开论文可继续未完成的页面，空白页可点「重试空页」。CLI 启动后立即返回，用 `--status` 查看进度，`--install` 允许下载缺失的语言包，`--retry-empty` 同时重试未识别到文字的页面。
- **内容与隐私** 只对未提取到文字的整页识别，跳过已有文本的页面，包括带可提取页眉的扫描页。OCR 不调用模型厂商或远程识别服务。识别文字与位置保存在本地文献库，可供选字、高亮、检索和问答使用，下载原文仍是原始 PDF。主动使用 AI 问答或速读时，相关文本会按模型配置发送给所选厂商。公式、表格、多栏及模糊扫描页请对照原文核实。

## Docker Compose

复制 .env.example 为 .env，设置随机的 POSTGRES_PASSWORD，建议使用 32 字节随机十六进制字符串。可以使用下面的命令生成。已有数据库请保持密码一致。

~~~sh
python -c "import secrets; print(secrets.token_hex(32))"
docker compose up -d --build
docker compose ps
docker compose logs -f app worker
~~~

同样访问 http://127.0.0.1:8765 。Compose 使用独立的 PostgreSQL 16、pgvector 扩展、Redis 和 RQ worker。静态前端由 app 提供。全文索引使用 PostgreSQL 文本检索，问答使用本地文本分段与词匹配，不调用向量服务。Docker Desktop 访问宿主机模型时使用 host.docker.internal。通过 `docker compose down` 停止服务，保留数据卷。Docker 和本机 SQLite 是两套独立数据，迁移可使用归档工具。

## 备份和恢复

「我的文献库」可导出元数据、笔记、高亮和对话 JSON。完整备份使用以下命令，先等下载及 OCR 结束并停止应用。归档包含 PDF、OCR 文字和坐标、笔记、对话、研究描述、精选推荐及加密后的密钥，需另行保管原主密钥。只恢复自己信任的归档。

~~~powershell
.\.venv\Scripts\python.exe -m backend.archive backup library.zip
~~~

恢复前设置空的 DATA_DIR 并将原 master.key 放入该目录，或设置相同 MASTER_KEY。使用外部数据库时还需将 DATABASE_URL 指向空库。恢复过程校验 PDF 哈希和密钥，拒绝覆盖现有记录。

~~~powershell
.\.venv\Scripts\python.exe -m backend.archive restore library.zip
~~~

Compose 下，先运行 `docker compose stop app worker`。用 `docker compose run --rm app python -m backend.archive backup /data/library.zip` 生成归档，使用 `docker compose cp app:/data/library.zip ./library.zip` 复制到本机。若未指定 MASTER_KEY，另行复制 /data/master.key 并安全保管。恢复时将文件放入目标空环境的 files 卷，执行同样的 run 命令并把 backup 换成 restore。完成后运行 `docker compose up -d`。

## 开发与测试

FastAPI 接口说明在 [本机 API 文档](http://127.0.0.1:8765/docs)，所有业务端点使用 /api 前缀。前端热更新可将 DEV_ORIGIN 设为 http://127.0.0.1:3000 后启动后端，在 web 目录执行 `npm run dev`。

~~~powershell
uv pip install -r requirements-test.txt
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe -m tests.browser
.\.venv\Scripts\python.exe -m tests.browser_ocr
~~~

OCR 浏览器回归脚本使用模拟识别结果。pytest 检测到英文语言包后会实际识别纯图片 PDF，两个语言包齐全时还会验证中英文混排、中文路径、选字坐标、正文检索和跳过原生文字页。语言包缺失时跳过对应测试，不会自动下载模型。

浏览器测试需要已构建前端和本机 Chrome，也可通过 BROWSER_CHANNEL 切换浏览器。测试使用临时数据库、生成的两页 PDF 和本机模拟模型。不会修改日常文献库，也不会调用付费 API。


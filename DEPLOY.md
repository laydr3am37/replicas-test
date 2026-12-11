# 部署说明（仓库建好后一条命令完成）

仓库 `laydr3am37/replicas-test` 建好后，在此目录执行：

```bash
git remote add origin https://github.com/laydr3am37/replicas-test.git 2>/dev/null || true
git push -u origin main
gh api -X POST /repos/laydr3am37/replicas-test/pages -f "source[branch]=main" -f "source[path]=/"
gh api /repos/laydr3am37/replicas-test/pages --jq '.status,.html_url'
```

线上地址：https://panel.l37.loc.cc/ （接口 https://api.l37.loc.cc）

## 自定义域名（2026-12-12）

- 仓库根 `CNAME` = `panel.l37.loc.cc`；Cloudflare 下 `panel` 是 CNAME→`laydr3am37.github.io` 的橙云代理。
- 仓库 Pages 设置里 `cname` 要等于该域名，否则 Pages 域名会掉。设置命令：
  `gh api -X PUT /repos/laydr3am37/replicas-test/pages -f cname=panel.l37.loc.cc`
- 旧地址 https://laydr3am37.github.io/replicas-test/ 自动 301 到新域名。

## GitHub App 需要的权限（在仓库创建处勾选）

- 建仓这一动作需要 App 具备账号级 **Administration: Read and write**（或用户在网页/客户端手动建空仓）
- 开启 Pages 需要 App 具备仓库级 **Pages: Read and write**
- 仓库要给 App 授权（Settings → GitHub Apps → Pickle → Repository access 勾选 replicas-test）
- **缺 `Workflows` 权限（2026-12-12 实测）**：任何 `.github/workflows/*.yml` 的新建/修改都会被拒（git push 报 `refusing to allow a GitHub App to create or update workflow … without workflows permission`，Contents / Git Data API 同样 403）。所以工作流文件只能在 GitHub 网页编辑器里建或改（或用 `?filename=&value=` 预填链接免手打缩进）；改完推给 Actions 只靠 `gh workflow run`（这个权限是有的）。

## 宏观数据自动更新（GitHub Actions，2026-12-12 起）

- 工作流 `.github/workflows/macro-daily.yml`：`schedule: cron "0 0 * * *"`（UTC 00:00 = 北京 08:00）+ `workflow_dispatch`，权限 `contents: write`，只跑 `bash scripts/macro_daily.sh`。
- 脚本内部：私有文件守卫（`data.json` / `public/assets.json` / `public/concerts.json` / `.notes-service.key` 一旦被跟踪就报错退出）→ 抓取（整体 3 轮重试）→ 校验 6 标的 / 365 天 → **只 `git add public/macro.json`** → 提交推送。跑不了 `build.py`（它要读私人 `data.json`），也不需要：页面优先 `fetch public/macro.json`。
- 手动补跑：`gh workflow run macro-daily.yml -R laydr3am37/replicas-test --ref main`，然后 `gh run list -R laydr3am37/replicas-test --limit 3`。
- 本机 `deploy.sh` 推送前会先 rebase 远端，避免与 Actions 的提交冲突。

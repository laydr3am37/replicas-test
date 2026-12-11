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

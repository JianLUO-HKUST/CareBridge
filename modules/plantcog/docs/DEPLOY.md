# 部署到自己的服务器

在服务器上：

```bash
git clone https://github.com/ChengwenE/plantcog.git
cd plantcog
# 把本机 .env 拷到服务器项目根目录，不要提交
docker build -t plantcog .
docker run -d --name plantcog --restart unless-stopped -p 8787:8787 --env-file .env plantcog
```

浏览器打开 `http://服务器IP:8787/`

密钥只放服务器 `.env`，不要进 git。

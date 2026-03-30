const fs = require('fs');
const path = require('path');

function checkEnvironmentConfig() {
    console.log('=== 环境配置检查 ===\n');
    
    // 检查环境文件
    const envFiles = ['.env.development', '.env.production'];
    
    envFiles.forEach(file => {
        const filePath = path.join(__dirname, file);
        if (fs.existsSync(filePath)) {
            console.log(`✓ 找到配置文件: ${file}`);
            const content = fs.readFileSync(filePath, 'utf8');
            console.log(`  内容预览:`);
            content.split('\n').forEach(line => {
                if (line.trim() && !line.startsWith('#')) {
                    console.log(`    ${line}`);
                }
            });
            console.log('');
        } else {
            console.log(`✗ 缺少配置文件: ${file}\n`);
        }
    });
    
    // 检查关键配置
    const productionEnv = path.join(__dirname, '.env.production');
    if (fs.existsSync(productionEnv)) {
        const content = fs.readFileSync(productionEnv, 'utf8');
        const lines = content.split('\n');
        
        console.log('=== 关键配置检查 ===');
        
        // 检查API地址
        const apiBaseUrl = lines.find(line => line.includes('VITE_API_BASE_URL'));
        if (apiBaseUrl) {
            const url = apiBaseUrl.split('=')[1]?.trim();
            if (url && (url.includes('127.0.0.1') || url.includes('localhost'))) {
                console.log('⚠️  警告: 生产环境API地址仍为本地地址');
                console.log(`   当前配置: ${url}`);
                console.log('   请修改为实际的后端服务公网地址\n');
            } else if (url) {
                console.log('✓ API地址配置正确');
                console.log(`  地址: ${url}\n`);
            }
        }
        
        // 检查WebSocket地址
        const wsEndpoint = lines.find(line => line.includes('VITE_APP_WS_ENDPOINT'));
        if (wsEndpoint) {
            const wsUrl = wsEndpoint.split('=')[1]?.trim();
            console.log(`WebSocket配置: ${wsUrl || '未配置'}\n`);
        }
    }
    
    console.log('=== 部署建议 ===');
    console.log('1. 确保后端服务已部署并可访问');
    console.log('2. 修改 .env.production 中的 VITE_API_BASE_URL 为实际后端地址');
    console.log('3. 配置Nginx反向代理处理API请求');
    console.log('4. 执行 npm run build 重新构建项目');
    console.log('5. 部署构建后的 dist 目录到服务器\n');
}

// 执行检查
checkEnvironmentConfig();
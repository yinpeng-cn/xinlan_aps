const fs = require('fs');
const path = require('path');

// 修复打包后的问题
function fixBuildIssues() {
  const distPath = path.join(__dirname, 'dist');
  
  // 修复JS文件
  const jsPath = path.join(distPath, 'js');
  if (fs.existsSync(jsPath)) {
    const jsFiles = fs.readdirSync(jsPath);
    jsFiles.forEach(file => {
      if (file.startsWith('.pnpm.')) {
        const oldPath = path.join(jsPath, file);
        const newPath = path.join(jsPath, `pkg_pnpm.${file.substring(6)}`);
        fs.renameSync(oldPath, newPath);
        console.log(`Renamed: ${file} -> pkg_pnpm.${file.substring(6)}`);
      }
    });
  }
  
  // 修复CSS文件
  const cssPath = path.join(distPath, 'css');
  if (fs.existsSync(cssPath)) {
    const cssFiles = fs.readdirSync(cssPath);
    cssFiles.forEach(file => {
      if (file.startsWith('.pnpm.')) {
        const oldPath = path.join(cssPath, file);
        const newPath = path.join(cssPath, `pkg_pnpm.${file.substring(6)}`);
        fs.renameSync(oldPath, newPath);
        console.log(`Renamed: ${file} -> pkg_pnpm.${file.substring(6)}`);
      }
    });
  }
  
  // 更新index.html中的引用
  const indexPath = path.join(distPath, 'index.html');
  if (fs.existsSync(indexPath)) {
    let content = fs.readFileSync(indexPath, 'utf8');
    
    // 替换.pnpm引用为pkg_pnpm
    content = content.replace(/\.pnpm\./g, 'pkg_pnpm.');
    
    fs.writeFileSync(indexPath, content, 'utf8');
    console.log('Updated index.html references');
  }
  
  console.log('Build fix completed!');
}

// 执行修复
fixBuildIssues();
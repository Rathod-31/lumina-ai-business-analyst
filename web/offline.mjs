import {build} from 'esbuild'
import {readFileSync,writeFileSync} from 'node:fs'
const {outputFiles}=await build({
  stdin:{contents:"import {createRoot} from 'react-dom/client';import App from './app/page';createRoot(document.getElementById('root')).render(<App/>)",loader:'tsx',resolveDir:process.cwd()},
  jsx:'automatic',bundle:true,write:false,minify:true,legalComments:'eof',define:{'process.env.NEXT_PUBLIC_WORKSPACE_API':'undefined','process.env.NODE_ENV':'"production"'}
})
const style=readFileSync('app/styles.css','utf8')
writeFileSync('Lumina.html','<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'unsafe-inline\'; connect-src \'none\'"><title>Lumina · Sales workspace</title><style>'+style+'</style></head><body><div id="root"></div><script>'+outputFiles[0].text.replace(/<\/script/gi,'<\\/script')+'</script></body></html>')

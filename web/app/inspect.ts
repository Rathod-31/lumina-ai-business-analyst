import {parse} from './data'
import {profile} from './profile'
import {recommendations} from './context'

// Let the browser paint before each synchronous stage and ignore replaced files.
export async function inspectCsv(file:File,current:()=>boolean,progress:(message:string)=>void){
  const step=async(message:string)=>{
    if(!current())return false
    progress(message)
    await new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())))
    return current()
  }
  if(!await step('Reading CSV…'))return
  const text=await file.text()
  if(!await step('Checking headers and row widths…'))return
  const sheet=parse(text,file.name)
  if(!await step('Profiling '+sheet.rows.length+' rows…'))return
  const report=profile(sheet)
  if(!await step('Matching columns to business metrics…'))return
  const info=recommendations(report)
  const metric=info.metrics[0]?.index??-1
  const group=metric===report.group?report.metric:report.group
  return {sheet,report,metric,group}
}

/** Present a computed result in at most 32 updates. Never commit a cancelled turn. */
export function reveal(reply:string,instant:boolean,current:()=>boolean,
  partial:(text:string)=>void,complete:()=>void,
  schedule:(next:()=>void)=>void=next=>{setTimeout(next,42)}){
  const words=reply.match(/\S+\s*/g)??[]
  const stride=Math.max(1,Math.ceil(words.length/32))
  let index=instant?words.length:0
  function update(){
    if(!current())return
    index+=stride
    if(index>=words.length){complete();return}
    partial(words.slice(0,index).join(''))
    schedule(update)
  }
  update()
}

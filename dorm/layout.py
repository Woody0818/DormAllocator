"""按内容区实际位置计算剩余高度；只操作本页面的结果滚动容器。"""
import streamlit.components.v1 as components

def fit_result_panel():
    components.html("""<script>
    (()=>{try{
      const host=window.parent, doc=host.document;
      if(host.__dormPanelFitCleanup) host.__dormPanelFitCleanup();
      let pending=false;
      function fit(){pending=false;
        const content=doc.querySelector('[class*="st-key-scheme_content_"]');
        const directory=doc.querySelector('.st-key-scheme_directory');
        if(!content)return;
        // 主页面滚动到结果区以上时，不得用负top无限扩大面板高度。
        const height=Math.max(180,host.innerHeight-Math.max(80,content.getBoundingClientRect().top)-20);
        if(Math.abs(parseFloat(content.style.height||'0')-height)>1)content.style.height=height+'px';
        content.style.maxHeight=height+'px';content.style.minHeight='0';content.style.flex='0 0 auto';
        if(directory)directory.style.maxHeight=Math.max(180,host.innerHeight-directory.getBoundingClientRect().top-20)+'px';
      }
      function schedule(){if(!pending){pending=true;host.requestAnimationFrame(fit);}}
      const observer=new MutationObserver(schedule);observer.observe(doc.body,{childList:true,subtree:true});
      const main=doc.querySelector('[data-testid="stMain"]');
      host.addEventListener('resize',schedule);if(main)main.addEventListener('scroll',schedule,{passive:true});
      function cleanup(){observer.disconnect();host.removeEventListener('resize',schedule);if(main)main.removeEventListener('scroll',schedule);}
      host.__dormPanelFitCleanup=cleanup;
      window.addEventListener('unload',()=>{if(host.__dormPanelFitCleanup===cleanup)cleanup();});
      schedule();setTimeout(schedule,150);setTimeout(schedule,600);
    }catch(e){/* 无法访问父页面时保留CSS高度回退。 */}})();
    </script>""",height=0,width=0)

import type {Row} from './model'
export const blocks=['Начало','Диалог','Условие','Сбор данных','Знания','API','Перезвон','Отказ','Передача человеку','Завершение'] as const
export type ScenarioNode={id:string,type:typeof blocks[number],name:string,x:number,y:number,text:string,goal?:string,example?:string,questions?:string,answers?:string,ending?:string,field?:string,resource?:string,limit?:number}
export type ScenarioEdge={id:string,source:string,target:string,label:string}
export type Scenario={id:string,name:string,nodes:ScenarioNode[],edges:ScenarioEdge[]}
export type ScenarioVersion=Scenario & {version:number}
export type SchemaField={id:string,name:string,type:'string'|'number'|'boolean'|'datetime'|'enum',required?:boolean,unit?:string,options?:string,description?:string,example?:string,min?:string,max?:string}
export type RepeatableGroup={id:string,name:string,fields:SchemaField[]}
export type DataSchema={fields:SchemaField[],groups:RepeatableGroup[]}
export type FunnelStage={id:string,name:string,color:string,final?:boolean,description?:string,action?:Next,condition?:string}
export type Funnel=FunnelStage[]
export type Technical='queued'|'dialing'|'ringing'|'answered'|'busy'|'failed'|'no_answer'|'rejected'
export type Next='complete'|'retry'|'callback_evening'|'schedule_date'|'manager_review'
export type Decision='active'|'refused_non_target'|'refused_do_not_call'
export type RuleCondition={field:string,op:string,value:string,mode?:string}
export type RuleAction={kind:string,value:string}
export type BusinessRule={id:string,priority:number,join:'AND'|'OR',conditions:RuleCondition[],actions:RuleAction[]}
export type Delivery = {
  provider?: string
  caller_id: string
  timezone: string
  work_window_start: string
  work_window_end: string
  max_retries: number
  retry_interval_minutes: number
  silence_hangup_seconds: number
  post_call_webhook_url: string | null
  concurrency: number
}
export type CampaignConfig={id:string,name:string,number?:string,delivery?:Delivery,serverId?:string,useVoximplant?:boolean,telephonyProvider?:"demo"|"voximplant_ru"|"asterisk"|"asterisk_mobile",silenceSeconds?:number,postCallWebhook?:string,instructions?:string,goal:string,description:string,expected:string,contacts:string[],agent:string,scenario:Scenario,schema:DataSchema,funnel:Funnel,rules:BusinessRule[],knowledge:string[],tools:string[],profile:string,start:string,end:string,zone:string,parallel:number,attempts:number,interval:number,schedule:string,stop:string}
export type AgentVersion=Row
export type KnowledgeBase=Row
export type ApiTool=Row
export type TelephonyProfile=Row
export type CampaignVersion={id:string,created:string,config:CampaignConfig,agent:AgentVersion,knowledge:KnowledgeBase[],tools:ApiTool[],phone:TelephonyProfile}
export type ContactList={id:string,name:string,contacts:string[],updated:string}
export type CampaignContact={campaign:string,contact:string,stage:string,next:Next,decision:Decision}
export type QueueItem={id:string,campaign:string,contact:string,due:string,type:string,attempt:number,reason:string,previous?:string}
export type Callback=QueueItem & {previous:string}
export type Evidence={source:string,quote:string}
export type ExtractedValue=string|number|boolean|null
export type Values=Record<string,ExtractedValue>
export type ResultItem={item_id:string,group:string,values:Values}
export type ResultRecord=CampaignContact & {id:string,call:string,values:Values,items:ResultItem[],sources:Record<string,Evidence>,history:string[],errors:string[]}
export type ToolCall={tool_call_id:string,time:number,parameters:string,tool:string,status:number,ms:number,response:string,key?:string}
export type NodeExecution={node:string,time:number,question:string,answer:string,edge?:string}
export type ScenarioExecution={path:NodeExecution[],tools:ToolCall[],values:Values,items:ResultItem[],sources:Record<string,Evidence>,intent:string}
export type CallAttempt=ScenarioExecution & {version:string,technical:Technical,post:'pending'|'processing'|'done'|'error',type:string,attempt:number}
export type Refusal={id:string,contact:string,phone:string,campaign:string,call:string,decision:Decision,reason:string,quote:string,review?:string}
export type Voice={format:2,lists:ContactList[],scenarios:ScenarioVersion[],published:ScenarioVersion[],knowledge:KnowledgeBase[],tools:ApiTool[],drafts:Record<string,CampaignConfig>,versions:CampaignVersion[],queue:QueueItem[],attempts:Record<string,CallAttempt>,results:ResultRecord[],refusals:Refusal[]}

export type ItemMapping={group:string,field:string,position:number,path:string}

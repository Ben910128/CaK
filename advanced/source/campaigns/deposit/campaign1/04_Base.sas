/* TERM | maturing principal | 04_Base.sas | 202611 */
/* 主属性 metric_wan 保持源金额，除以 10000 后只改变展示单位。 */
proc sql;
 create table work.joined as
 select c.cust_id,
        c.age,
        c.status,
        c.segment,
        c.region,
        c.branch_id,
        c.email,
        c.mobile,
        c.email_ok,
        c.sms_ok,
        c.risk_level,
        m.metric,
        m.accounts,
        m.observations,
        m.first_event-"&asof."d as days_to_event,
        coalesce(s.decile,9) as decile
 from work.eligible_customer c
 inner join work.measure m
 on c.cust_id=m.cust_id
 left join work.buckets s
 on c.cust_id=s.cust_id
 where c.email_ok='Y' or c.sms_ok='Y';
quit;
/* Holdout assignment must be reproducible across channels. */
proc sql;
 create table wrk.base as
 select cust_id, age, status, segment,
        region, branch_id, email, mobile,
        email_ok, sms_ok, risk_level,
        metric,
        metric / 10000 as metric_wan,
        accounts,
        case
         when days_to_event between 0 and 14 then 1
         when metric>=2*&threshold. then 2
         else 3
        end as priority,
        case when mod(cust_id,&control_mod.)=0
             then 1 else 0 end as holdout,
        "&batch." as offer_id
 from work.joined
 where %eligible
 and risk_level<=5;
quit;
data wrk.base;
 set wrk.base;
 if metric_wan>100 then priority=1;
run;

/* Reconcile this step by priority before downstream selection. */
proc sql;
 create table work.audit_04_base as
 select priority,
        count(*) as row_count,
        count(distinct cust_id) as unique_customers,
        sum(missing(metric)) as missing_measure,
        sum(metric) as total_measure,
        min(metric) as low_measure,
        max(metric) as high_measure,
        avg(metric) as avg_measure,
        std(metric) as sd_measure
 from wrk.base
 group by priority
 order by priority;
quit;
proc print data=work.audit_04_base noobs;
 var priority row_count unique_customers
     missing_measure total_measure
     low_measure high_measure avg_measure sd_measure;
 format total_measure avg_measure comma18.2;
 sum row_count missing_measure;
run;

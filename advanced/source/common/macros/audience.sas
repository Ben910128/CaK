/* 合规规则使用运行批次的实际门槛，不借用其他批次的值。 */
%macro adult;
    age >= 18 and age <= 85
%mend;
%macro eligible;
    %adult and metric >= &floor_amt. and status = 'ACTIVE'
%mend;
%macro suppress(src=wrk.base,dst=wrk.clean);
 proc sql;
 create table &dst. as
 select b.*
 from &src. b
 left join crm.exclusion e
 on b.cust_id=e.cust_id
 where e.cust_id is null;
 quit;
%mend;
%macro by_region(src=,dst=);
 proc sql;
 create table &dst. as
 select region, segment,
 count(*) as n,
 sum(metric) as total_metric,
 avg(metric) as avg_metric,
 min(metric) as low_metric,
 max(metric) as high_metric
 from &src.
 group by region, segment;
 quit;
%mend;
%macro audit_flags(ds);
 proc freq data=&ds.;
 tables region*segment
        segment*email_ok
        segment*sms_ok
        region*holdout / missing;
 run;
%mend;
%macro unused_legacy;
 data work.discontinued;
 set hist.old_audience;
 where risk_level=9;
 run;
%mend;
%macro stratify(ds=,rate=0.1);
 proc sort data=&ds. out=work.ordered_sample;
 by segment;
 run;
 proc surveyselect data=work.ordered_sample
 out=work.sample_ids
 method=srs
 samprate=&rate.
 seed=1781;
 strata segment;
 id cust_id;
 run;
%mend;
%macro downstream;
 proc sql;
 create table work.monitor as
 select cust_id,
        metric,
        segment,
        priority
 from wrk.clean
 where holdout=0;
 quit;
%mend;

/* BOND | largest callable lot | 03_Signal.sas | 202611 */
/* Stress testing alternative data sources, dynamic SQL and generated code. */
proc sql;
 create table work.lots as
 select cust_id, face_value, call_dt
 from ods.bond_lot
 where call_dt >= "&asof."d
 union all corr
 select cust_id, face_value, call_dt
 from hist.bond_lot
 where call_dt < "&asof."d;
quit;
data work.signal;
 set work.lots;
 horizon=intck('day',"&asof."d,call_dt);
 select;
  when (horizon<0) score=0;
  when (horizon<=30) score=face_value;
  when (horizon<=60) score=face_value*0.8;
  otherwise score=face_value*0.5;
 end;
run;
proc sql;
 create table work.bucket_totals as
 select cust_id,
        sum(score) as score
 from work.signal
 group by cust_id;
quit;
proc rank data=work.bucket_totals out=work.buckets groups=10;
 var score;
 ranks decile;
run;
data work.routes;
 length route $8;
 input route $;
 datalines;
EMAIL
SMS
;
run;
data _null_;
 set work.routes;
 call execute(cats('%nrstr(%put) NOTE: channel=',route,';'));
run;
%dispatch(name=route,n=2);
%month_tables(lib=hist,months=3);

/* Reconcile this step by decile before downstream selection. */
proc sql;
 create table work.audit_03_signal as
 select decile,
        count(*) as row_count,
        count(distinct cust_id) as unique_customers,
        sum(missing(score)) as missing_measure,
        sum(score) as total_measure,
        min(score) as low_measure,
        max(score) as high_measure,
        avg(score) as avg_measure,
        std(score) as sd_measure
 from work.buckets
 group by decile
 order by decile;
quit;
proc print data=work.audit_03_signal noobs;
 var decile row_count unique_customers
     missing_measure total_measure
     low_measure high_measure avg_measure sd_measure;
 format total_measure avg_measure comma18.2;
 sum row_count missing_measure;
run;

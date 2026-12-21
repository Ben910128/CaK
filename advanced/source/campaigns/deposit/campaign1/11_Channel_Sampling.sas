/* Account-level flags, indexed table maintenance and control sampling. */
proc sort data=wrk.target out=work.population;
 by segment cust_id;
run;
%stratify(ds=work.population,rate=0.05);
data work.high_value(keep=cust_id metric segment)
     work.standard(keep=cust_id metric segment);
 set work.population;
 if metric >= 3*&threshold. then output work.high_value;
 else output work.standard;
run;
data work.sample_log;
 length sample_type $12;
 set work.high_value(in=high)
     work.standard(in=normal);
 if high then sample_type='High';
 else if normal then sample_type='Regular';
run;
proc datasets library=work nolist;
 modify sample_log;
 index create cust_id / unique;
 index create by_class=(sample_type segment);
quit;
data work.index_lookup;
 set work.sample_ids;
 set work.sample_log key=cust_id / unique;
 if _iorc_ ne 0 then do;
  _error_=0;
  lookup_status=0;
 end;
 else lookup_status=1;
run;
proc sql;
 create table work.top_clients as
 select a.cust_id,
        a.segment,
        a.metric
 from work.population a
 where a.metric > (
   select avg(b.metric)
   from work.population b
   where a.segment=b.segment
 )
 and exists (
   select *
   from work.index_lookup c
   where c.cust_id=a.cust_id
 );
quit;
proc compare base=work.population
 compare=wrk.target
 out=work.deltas
 outnoequal outbase outcomp outdif noprint;
 var metric accounts;
run;
proc means data=work.top_clients n mean p95;
 class segment;
 var metric;
run;
proc print data=work.index_lookup(obs=20);
 var cust_id lookup_status;
run;
